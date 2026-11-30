"""The bootstrap's MS3 part (AQ10, M41): each agent's Mattermost bot and its token.

Every agent has its own bot (H3), named by its spec's ``bot`` (M2). On every start, as the
seed's admin:
- Mattermost's settings the platform needs are switched on: bot accounts, the access tokens
  bots sign in with, and the app's approval-button URL among the internal hosts Mattermost
  may call.
- A bot whose token on file still works is kept. Otherwise the bot is found (and enabled) or
  created, and gets a new token; a new bot also joins the Mattermost team and its owning
  team's channel. An existing bot isn't added again: removing it from a channel is how a team
  opts out (H3).
- The key that signs approval buttons is made once.
- MS4: the shared reader bot ``foo-agents``, a system admin, whose token the Mattermost MCP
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

from coworkers_platform.chat import ACTIONS_KEY_SECRET, bot_secret
from coworkers_platform.management import LoadedSpec, SpecError, list_specs
from coworkers_platform.secrets import SecretsError, SecretsStore
from coworkers_platform.settings import Settings
from coworkers_platform.tool_gateway import MATTERMOST_READER_SECRET

log = logging.getLogger(__name__)

ADMIN_LOGIN = "admin"
READER = "foo-agents"


class MattermostSetupError(Exception):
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


async def _admin_token(client: httpx.AsyncClient, settings: Settings) -> str:
    if settings.mattermost_admin_password is None:
        raise MattermostSetupError("the Mattermost admin password is needed to set up the bots")
    login = await client.post(
        "/api/v4/users/login",
        json={
            "login_id": ADMIN_LOGIN,
            "password": settings.mattermost_admin_password.get_secret_value(),
        },
    )
    if login.status_code == 401:
        raise MattermostSetupError("Mattermost refused the admin password")
    _check(login, "sign the admin in")
    return login.headers["Token"]


async def _ensure_config(client: httpx.AsyncClient, settings: Settings) -> None:
    config = _check(await client.get("/api/v4/config"), "read its config")
    service = config["ServiceSettings"]
    patch: dict[str, Any] = {}
    if not service.get("EnableBotAccountCreation"):
        patch["EnableBotAccountCreation"] = True
    if not service.get("EnableUserAccessTokens"):
        patch["EnableUserAccessTokens"] = True  # bots sign in with access tokens
    host = urlsplit(settings.mattermost_actions_url or "").hostname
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


async def _reader_works(client: httpx.AsyncClient, token: str) -> bool:
    resp = await client.get("/api/v4/users/me", headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 401:
        return False
    me = _check(resp, "check the reader token")
    roles = (me.get("roles") or "").split()
    return me.get("username") == READER and bool(me.get("is_bot")) and "system_admin" in roles


async def _new_reader_token(client: httpx.AsyncClient, admin: httpx.AsyncClient) -> str:
    """The reader bot, found (and enabled) or created, made a system admin, and a new token."""
    found = await admin.get(f"/api/v4/users/username/{READER}")
    if found.status_code == 200:
        user = found.json()
        if not user.get("is_bot"):
            raise MattermostSetupError(f"{READER!r} is a person's username, not a bot")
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
                    "username": READER,
                    "display_name": "Foo Agents (reads)",
                    "description": "Reads Mattermost for platform agents, as the requester.",
                },
            ),
            "create the reader bot",
        )
        bot_id = made["user_id"]
        log.info("created the Mattermost reader bot", extra={"bot": READER})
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
    if not await _reader_works(client, made["token"]):
        raise MattermostSetupError("the new reader token doesn't work")
    return made["token"]


async def _join(
    client: httpx.AsyncClient, settings: Settings, bot_id: str, team: str | None
) -> None:
    """A new bot joins the Mattermost team and its owning team's channel, if there's one."""
    mm_team = _check(
        await client.get(f"/api/v4/teams/name/{settings.mattermost_team}"), "find the team"
    )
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


async def _bot(client: httpx.AsyncClient, settings: Settings, loaded: LoadedSpec) -> str:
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
    await _join(client, settings, created["user_id"], None if loaded.company_wide else loaded.team)
    log.info("created a Mattermost bot", extra={"bot": loaded.bot, "agent": loaded.agent})
    return created["user_id"]


async def _token_on_file(conn: Any, store: SecretsStore, bot: str) -> str | None:
    try:
        return await store.get(conn, bot_secret(bot), kind="api_key")
    except SecretsError:
        log.warning("a bot token on file doesn't decrypt; replacing it", extra={"bot": bot})
        return None


async def _new_token(
    client: httpx.AsyncClient, admin: httpx.AsyncClient, settings: Settings, loaded: LoadedSpec
) -> str:
    bot_id = await _bot(admin, settings, loaded)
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
    settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
) -> None:
    if not settings.mattermost_url:
        log.info("no Mattermost configured; skipping the agents' bots")
        return
    if settings.secrets_key is None:
        raise MattermostSetupError("the secrets key is needed to keep the bot tokens")
    try:
        specs = list_specs(settings.config_dir)
    except SpecError as e:
        raise MattermostSetupError(f"the agent specs don't load: {e}") from e
    store = SecretsStore(settings.secrets_key.get_secret_value())
    url = settings.database_url.get_secret_value()
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as conn,
        httpx.AsyncClient(
            base_url=settings.mattermost_url, timeout=20, transport=transport
        ) as client,
    ):
        await _wait_ready(client)
        if await store.get(conn, ACTIONS_KEY_SECRET, kind="secret") is None:
            await store.put(conn, ACTIONS_KEY_SECRET, random.token_hex(32), kind="secret")
            log.info("made the key that signs approval buttons")
        try:
            reader = await store.get(conn, MATTERMOST_READER_SECRET, kind="api_key")
        except SecretsError:
            reader = None
        reader_ok = reader is not None and await _reader_works(client, reader)
        if reader_ok:
            log.info("reader token on file works", extra={"bot": READER})
        missing = []
        for loaded in specs:
            token = await _token_on_file(conn, store, loaded.bot)
            if token is not None and await _token_works(client, token, loaded.bot):
                log.info("bot token on file works", extra={"bot": loaded.bot})
            else:
                missing.append(loaded)
        if settings.mattermost_admin_password is None and not missing and reader_ok:
            log.info(
                "every bot token works; no admin password, so Mattermost's settings aren't checked"
            )
            return
        async with httpx.AsyncClient(
            base_url=settings.mattermost_url,
            timeout=20,
            transport=transport,
            headers={"Authorization": f"Bearer {await _admin_token(client, settings)}"},
        ) as admin:
            await _ensure_config(admin, settings)
            failed = []
            if not reader_ok:
                try:
                    token = await _new_reader_token(client, admin)
                except MattermostSetupError, httpx.HTTPError:
                    log.exception("couldn't set up the reader bot", extra={"bot": READER})
                    failed.append(READER)
                else:
                    await store.put(conn, MATTERMOST_READER_SECRET, token, kind="api_key")
                    log.info("stored the reader token", extra={"bot": READER})
            for loaded in missing:  # one bot's trouble mustn't keep the others from working
                try:
                    token = await _new_token(client, admin, settings, loaded)
                except MattermostSetupError, httpx.HTTPError:
                    log.exception("couldn't set up a bot", extra={"bot": loaded.bot})
                    failed.append(loaded.bot)
                    continue
                await store.put(conn, bot_secret(loaded.bot), token, kind="api_key")
                log.info("stored a bot token", extra={"bot": loaded.bot})
        if failed:
            raise MattermostSetupError(f"these bots aren't set up: {', '.join(failed)}")
