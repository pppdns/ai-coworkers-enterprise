"""The Mattermost connector's part of the bootstrap (AQ10, M41): each agent's Mattermost bot
and its token.

Every agent that's on has its own bot (H3), named by its spec's ``bot`` (M2). On every start, as
the tool's admin (``admin_login``):
- Mattermost's settings the platform needs are switched on: bot accounts, the access tokens
  bots sign in with, and the app's approval-button URL among the internal hosts Mattermost
  may call.
- A bot whose token on file still works is kept. Otherwise the bot is found (and enabled) or
  created, and gets a new token; a new bot also joins the Mattermost team and its owning
  team's channel. An existing bot isn't added again: removing it from a channel is how a team
  opts out (H3).
- Each bot is in the channels ``bot_channels`` names for it, added again on every start: the
  operator's setting decides those, not the channel's members (D30, R14).
- The key that signs approval buttons is made once.
- With the web console on (``COWORKERS_CONSOLE_URL``, R16): Mattermost's OAuth 2.0 provider is
  switched on, and the console's OAuth app is registered, trusted (no consent screen), with the
  console's callback; its ID and secret go to the secrets store. An app on file is kept, its
  callback added when missing; one that's gone is registered again.
- MS4: the shared reader bot, named by ``account_login``, a system admin, whose token the Mattermost MCP
  server reads with (``mattermost.reader``). It joins no team or channel: it checks the
  requester's membership and searches with a short-lived token of the requester's.

Tokens go to the secrets store (M12); older tokens aren't revoked, so another database the
same bot works with (a test run, a second checkout) keeps working.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets as random
import time
from typing import Any
from urllib.parse import urlsplit

import httpx
import psycopg

from coworkers_platform.chat import callback_url
from coworkers_platform.connectors.base import ConnectorSetupError, Setup
from coworkers_platform.connectors.mattermost.adapter import ACTIONS_KEY_SECRET, bot_secret
from coworkers_platform.connectors.mattermost.config import MattermostSettings
from coworkers_platform.connectors.mattermost.signin import (
    CONSOLE_CLIENT_SECRET,
    CONSOLE_SECRET_SECRET,
)
from coworkers_platform.management import LoadedSpec, SpecError, list_specs
from coworkers_platform.secrets import SecretsError, SecretsStore

log = logging.getLogger(__name__)

MATTERMOST_READER_SECRET = "mattermost.reader"  # noqa: S105 - the name; the value is in the store
CONSOLE_APP = "Coworkers console"  # the console's OAuth app (R16)


class MattermostSetupError(ConnectorSetupError):
    pass


async def _wait_ready(client: httpx.AsyncClient, within: float = 300.0) -> None:
    deadline = time.monotonic() + within  # Mattermost runs emulated on Apple Silicon: slow
    while True:
        try:
            if (await client.get("/api/v4/system/ping")).status_code == 200:
                return
        except httpx.TransportError:
            pass
        if time.monotonic() > deadline:
            raise MattermostSetupError("Mattermost didn't become ready")
        await asyncio.sleep(3)


def _check(resp: httpx.Response, what: str) -> Any:
    if resp.status_code >= 300:
        raise MattermostSetupError(
            f"Mattermost refused to {what}: {resp.status_code} {resp.text[:300]}"
        )
    return resp.json() if resp.content else None


async def _admin_token(client: httpx.AsyncClient, cfg: MattermostSettings) -> str:
    if (admin := cfg.admin()) is None:
        raise MattermostSetupError(cfg.unset("admin_login", "admin_password"))
    login_id, password = admin
    login = await client.post(
        "/api/v4/users/login", json={"login_id": login_id, "password": password}
    )
    if login.status_code == 401:
        raise MattermostSetupError("Mattermost refused the admin password")
    _check(login, "sign the admin in")
    return login.headers["Token"]


async def _ensure_config(
    client: httpx.AsyncClient, cfg: MattermostSettings, *, oauth: bool = False
) -> None:
    config = _check(await client.get("/api/v4/config"), "read its config")
    service = config["ServiceSettings"]
    patch: dict[str, Any] = {}
    if not service.get("EnableBotAccountCreation"):
        patch["EnableBotAccountCreation"] = True
    if not service.get("EnableUserAccessTokens"):
        patch["EnableUserAccessTokens"] = True  # bots sign in with access tokens
    if oauth and not service.get("EnableOAuthServiceProvider"):
        patch["EnableOAuthServiceProvider"] = True  # the console signs people in through it
    host = urlsplit(cfg.actions_url or "").hostname
    allowed = re.split(r"[\s,]+", service.get("AllowedUntrustedInternalConnections") or "")
    allowed = [h for h in allowed if h]
    if host and host not in allowed:
        patch["AllowedUntrustedInternalConnections"] = " ".join([*allowed, host])
    if patch:
        _check(
            await client.put("/api/v4/config/patch", json={"ServiceSettings": patch}),
            "change its config",
        )
        log.info("changed Mattermost's settings", extra={"settings": sorted(patch)})


async def _token_works(client: httpx.AsyncClient, token: str, username: str) -> bool:
    resp = await client.get("/api/v4/users/me", headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 401:
        return False
    me = _check(resp, "check a bot token")  # not a verdict on the token: don't replace it
    return me.get("username") == username and bool(me.get("is_bot"))


async def _reader_works(client: httpx.AsyncClient, token: str, reader: str) -> bool:
    resp = await client.get("/api/v4/users/me", headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 401:
        return False
    me = _check(resp, "check the reader token")
    roles = (me.get("roles") or "").split()
    return me.get("username") == reader and bool(me.get("is_bot")) and "system_admin" in roles


async def _new_reader_token(
    client: httpx.AsyncClient, admin: httpx.AsyncClient, cfg: MattermostSettings
) -> str:
    """The reader bot, found (and enabled) or created, made a system admin, and a new token."""
    reader = cfg.account_login
    found = await admin.get(f"/api/v4/users/username/{reader}")
    if found.status_code == 200:
        user = found.json()
        if not user.get("is_bot"):
            raise MattermostSetupError(f"{reader!r} is a person's username, not a bot")
        if user.get("delete_at"):
            _check(await admin.post(f"/api/v4/bots/{user['id']}/enable"), "enable the reader")
        bot_id = user["id"]
    else:
        if found.status_code != 404:
            _check(found, "look the reader up")
        made = _check(
            await admin.post(
                "/api/v4/bots",
                json={
                    "username": reader,
                    "display_name": f"{cfg.account_name} (reads)"[:64],
                    "description": "Reads Mattermost for platform agents, as the requester.",
                },
            ),
            "create the reader bot",
        )
        bot_id = made["user_id"]
        log.info("created the Mattermost reader bot", extra={"bot": reader})
    _check(
        await admin.put(
            f"/api/v4/users/{bot_id}/roles", json={"roles": "system_user system_admin"}
        ),
        "make the reader a system admin",
    )
    made = _check(
        await admin.post(
            f"/api/v4/users/{bot_id}/tokens", json={"description": "coworkers-platform"}
        ),
        "create the reader token",
    )
    if not await _reader_works(client, made["token"], reader):
        raise MattermostSetupError("the new reader token doesn't work")
    return made["token"]


async def _join(
    client: httpx.AsyncClient, cfg: MattermostSettings, bot_id: str, team: str | None
) -> None:
    """A new bot joins the Mattermost team and its owning team's channel, if there's one."""
    mm_team = _check(await client.get(f"/api/v4/teams/name/{cfg.team}"), "find the team")
    _check(
        await client.post(
            f"/api/v4/teams/{mm_team['id']}/members",
            json={"team_id": mm_team["id"], "user_id": bot_id},
        ),
        "add the bot to the team",
    )
    if team is None:
        return
    channel = await client.get(f"/api/v4/teams/{mm_team['id']}/channels/name/team-{team}")
    if channel.status_code == 404:
        return
    channel_id = _check(channel, "find the team's channel")["id"]
    _check(
        await client.post(f"/api/v4/channels/{channel_id}/members", json={"user_id": bot_id}),
        "add the bot to the team's channel",
    )


async def _channels(admin: httpx.AsyncClient, cfg: MattermostSettings, bot: str) -> None:
    """The bot in each channel ``bot_channels`` names for it, and so in the team: only the
    memberships missing are added. A channel that doesn't exist is logged and skipped."""
    user_id = _check(await admin.get(f"/api/v4/users/username/{bot}"), "look the bot up")["id"]
    team_id = _check(await admin.get(f"/api/v4/teams/name/{cfg.team}"), "find the team")["id"]
    if (await admin.get(f"/api/v4/teams/{team_id}/members/{user_id}")).status_code == 404:
        _check(
            await admin.post(
                f"/api/v4/teams/{team_id}/members", json={"team_id": team_id, "user_id": user_id}
            ),
            "add the bot to the team",
        )
    for name in cfg.bot_channels[bot]:
        found = await admin.get(f"/api/v4/teams/{team_id}/channels/name/{name}")
        if found.status_code == 404:
            log.warning("no such channel for a bot; skipped", extra={"bot": bot, "channel": name})
            continue
        channel_id = _check(found, f"find the channel {name}")["id"]
        member = await admin.get(f"/api/v4/channels/{channel_id}/members/{user_id}")
        if member.status_code == 200:
            continue
        if member.status_code != 404:
            _check(member, f"check the bot's membership of {name}")
        _check(
            await admin.post(f"/api/v4/channels/{channel_id}/members", json={"user_id": user_id}),
            f"add the bot to {name}",
        )
        log.info("added a bot to a channel", extra={"bot": bot, "channel": name})


async def ensure_console_app(
    admin: httpx.AsyncClient,
    conn: Any,
    store: SecretsStore,
    callback: str,
    *,
    name: str = CONSOLE_APP,
) -> str:
    """The console's OAuth app (R16), registered once, its ID and secret in the secrets store,
    and ``callback`` among its callbacks; returns its ID. An app on file that's gone from
    Mattermost is registered again; a lost secret is made anew."""
    client_id = await store.get(conn, CONSOLE_CLIENT_SECRET, kind="secret")
    secret = await store.get(conn, CONSOLE_SECRET_SECRET, kind="secret")
    app: dict[str, Any] | None = None
    if client_id:
        found = await admin.get(f"/api/v4/oauth/apps/{client_id}")
        if found.status_code == 200:
            app = found.json()
        elif found.status_code != 404:
            _check(found, "look the console's OAuth app up")
    if app is None:
        made = await admin.post(
            "/api/v4/oauth/apps",
            json={
                "name": name,
                "description": "Signs platform admins in to the coworkers web console.",
                "homepage": callback.split("/console/", 1)[0] + "/console/",
                "callback_urls": [callback],
                "is_trusted": True,  # the console asks for no access: skip the consent screen
            },
        )
        if made.status_code == 403:
            raise MattermostSetupError(
                "Mattermost refused to register the console's OAuth app: the admin needs the"
                " manage_oauth permission, which system_admin lacks in some 11.x releases"
                " before 11.5.2 (upgrade, or `mmctl permissions add system_admin manage_oauth`)"
            )
        app = _check(made, "register the console's OAuth app")
        log.info("registered the console's OAuth app in Mattermost", extra={"app": app["id"]})
    elif secret is None:
        app = _check(
            await admin.post(f"/api/v4/oauth/apps/{app['id']}/regen_secret"),
            "make a new secret for the console's OAuth app",
        )
        log.info("made a new secret for the console's OAuth app", extra={"app": app["id"]})
    else:
        callbacks = list(app.get("callback_urls") or [])
        if callback not in callbacks or not app.get("is_trusted"):
            app["callback_urls"] = (
                [*callbacks, callback] if callback not in callbacks else callbacks
            )
            app["is_trusted"] = True
            _check(
                await admin.put(f"/api/v4/oauth/apps/{app['id']}", json=app),
                "update the console's OAuth app",
            )
            log.info("added the console's callback to its OAuth app", extra={"app": app["id"]})
        return app["id"]
    await store.put(conn, CONSOLE_CLIENT_SECRET, app["id"], kind="secret")
    await store.put(conn, CONSOLE_SECRET_SECRET, app["client_secret"], kind="secret")
    log.info("stored the console's OAuth app", extra={"app": app["id"]})
    return app["id"]


async def _bot(client: httpx.AsyncClient, cfg: MattermostSettings, loaded: LoadedSpec) -> str:
    """The bot's user ID: found and enabled, or created (and joined to its team)."""
    found = await client.get(f"/api/v4/users/username/{loaded.bot}")
    if found.status_code == 200:
        user = found.json()
        if not user.get("is_bot"):
            raise MattermostSetupError(f"{loaded.bot!r} is a person's username, not a bot")
        if user.get("delete_at"):
            _check(await client.post(f"/api/v4/bots/{user['id']}/enable"), "enable the bot")
        return user["id"]
    if found.status_code != 404:
        _check(found, "look the bot up")
    created = _check(
        await client.post(
            "/api/v4/bots",
            json={
                "username": loaded.bot,
                "display_name": f"{loaded.agent.replace('-', ' ').title()} ({loaded.team})"[:64],
                "description": loaded.spec.description[:1024],
            },
        ),
        f"create the bot {loaded.bot}",
    )
    # A company-wide agent's bot joins no channel: people DM it or add it (M44).
    await _join(client, cfg, created["user_id"], None if loaded.company_wide else loaded.team)
    log.info("created a Mattermost bot", extra={"bot": loaded.bot, "agent": loaded.agent})
    return created["user_id"]


async def _token_on_file(conn: Any, store: SecretsStore, bot: str) -> str | None:
    try:
        return await store.get(conn, bot_secret(bot), kind="api_key")
    except SecretsError:
        log.warning("a bot token on file doesn't decrypt; replacing it", extra={"bot": bot})
        return None


async def _new_token(
    client: httpx.AsyncClient, admin: httpx.AsyncClient, cfg: MattermostSettings, loaded: LoadedSpec
) -> str:
    bot_id = await _bot(admin, cfg, loaded)
    made = _check(
        await admin.post(
            f"/api/v4/users/{bot_id}/tokens", json={"description": "coworkers-platform"}
        ),
        "create a bot token",
    )
    token = made["token"]
    if not await _token_works(client, token, loaded.bot):
        raise MattermostSetupError(f"the new token for {loaded.bot} doesn't work")
    return token


async def ensure_mattermost_bots(
    setup: Setup, cfg: MattermostSettings, *, transport: httpx.AsyncBaseTransport | None = None
) -> None:
    settings = setup.settings
    if settings.secrets_key is None:
        raise MattermostSetupError("the secrets key is needed to keep the bot tokens")
    try:
        specs = [s for s in list_specs(settings.config_dir, setup.catalog) if s.off is None]
    except SpecError as e:
        raise MattermostSetupError(f"the agent specs don't load: {e}") from e
    store = SecretsStore(settings.secrets_key.get_secret_value())
    url = settings.database_url.get_secret_value()
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as conn,
        httpx.AsyncClient(base_url=cfg.base_url, timeout=20, transport=transport) as client,
    ):
        await _wait_ready(client)
        if await store.get(conn, ACTIONS_KEY_SECRET, kind="secret") is None:
            await store.put(conn, ACTIONS_KEY_SECRET, random.token_hex(32), kind="secret")
            log.info("made the key that signs approval buttons")
        try:
            reader = await store.get(conn, MATTERMOST_READER_SECRET, kind="api_key")
        except SecretsError:
            reader = None
        reader_ok = reader is not None and await _reader_works(client, reader, cfg.account_login)
        if reader_ok:
            log.info("reader token on file works", extra={"bot": cfg.account_login})
        missing = []
        for loaded in specs:
            token = await _token_on_file(conn, store, loaded.bot)
            if token is not None and await _token_works(client, token, loaded.bot):
                log.info("bot token on file works", extra={"bot": loaded.bot})
            else:
                missing.append(loaded)
        bots = {loaded.bot for loaded in specs}
        for bot in sorted(cfg.bot_channels.keys() - bots):
            log.warning("bot channels name a bot no agent that's on has", extra={"bot": bot})
        console = settings.console_url
        console_ok = not console or (
            await store.get(conn, CONSOLE_SECRET_SECRET, kind="secret") is not None
        )
        if cfg.admin() is None and not missing and reader_ok:
            log.info(
                "every bot token works; no admin set, so Mattermost's settings and the bots'"
                " channels aren't checked"
            )
            if not console_ok:
                log.warning(
                    "the console has no OAuth app in Mattermost, and only the admin can make"
                    " it: set the admin login"
                )
            return
        async with httpx.AsyncClient(
            base_url=cfg.base_url,
            timeout=20,
            transport=transport,
            headers={"Authorization": f"Bearer {await _admin_token(client, cfg)}"},
        ) as admin:
            await _ensure_config(admin, cfg, oauth=bool(console))
            failed = []
            if console:
                try:
                    await ensure_console_app(admin, conn, store, callback_url(console))
                except MattermostSetupError, httpx.HTTPError:
                    log.exception("couldn't set up the console's OAuth app")
                    failed.append("the console's OAuth app")
            if not reader_ok:
                try:
                    token = await _new_reader_token(client, admin, cfg)
                except MattermostSetupError, httpx.HTTPError:
                    log.exception(
                        "couldn't set up the reader bot", extra={"bot": cfg.account_login}
                    )
                    failed.append(cfg.account_login)
                else:
                    await store.put(conn, MATTERMOST_READER_SECRET, token, kind="api_key")
                    log.info("stored the reader token", extra={"bot": cfg.account_login})
            for loaded in missing:  # one bot's trouble mustn't keep the others from working
                try:
                    token = await _new_token(client, admin, cfg, loaded)
                except MattermostSetupError, httpx.HTTPError:
                    log.exception("couldn't set up a bot", extra={"bot": loaded.bot})
                    failed.append(loaded.bot)
                    continue
                await store.put(conn, bot_secret(loaded.bot), token, kind="api_key")
                log.info("stored a bot token", extra={"bot": loaded.bot})
            for bot in sorted(cfg.bot_channels.keys() & bots - set(failed)):
                try:
                    await _channels(admin, cfg, bot)
                except MattermostSetupError, httpx.HTTPError:
                    log.exception("couldn't add a bot to its channels", extra={"bot": bot})
                    failed.append(bot)
        if failed:
            raise MattermostSetupError(f"these aren't set up: {', '.join(failed)}")
