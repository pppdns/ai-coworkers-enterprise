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

from foo_platform.chat import ACTIONS_KEY_SECRET, bot_secret
from foo_platform.management import LoadedSpec, SpecError, list_specs
from foo_platform.secrets import SecretsError, SecretsStore
from foo_platform.settings import Settings

log = logging.getLogger(__name__)

ADMIN_LOGIN = "admin"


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


async def _admin_client(client: httpx.AsyncClient, settings: Settings) -> httpx.AsyncClient:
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
    client.headers["Authorization"] = f"Bearer {login.headers['Token']}"
    return client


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


async def _join(client: httpx.AsyncClient, settings: Settings, bot_id: str, team: str) -> None:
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
    await _join(client, settings, created["user_id"], loaded.team)
    log.info("created a Mattermost bot", extra={"bot": loaded.bot, "agent": loaded.agent})
    return created["user_id"]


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
        admin = await _admin_client(client, settings)
        await _ensure_config(admin, settings)
        for loaded in specs:
            name = bot_secret(loaded.bot)
            try:
                token = await store.get(conn, name, kind="api_key")
            except SecretsError:
                log.warning("a bot token on file doesn't decrypt; replacing it")
                token = None
            if token is not None and await _token_works(client, token, loaded.bot):
                log.info("bot token on file works", extra={"bot": loaded.bot})
                continue
            bot_id = await _bot(admin, settings, loaded)
            made = _check(
                await admin.post(
                    f"/api/v4/users/{bot_id}/tokens", json={"description": "foo-platform"}
                ),
                "create a bot token",
            )
            token = made["token"]
            if not await _token_works(client, token, loaded.bot):
                raise MattermostSetupError(f"the new token for {loaded.bot} doesn't work")
            await store.put(conn, name, token, kind="api_key")
            log.info("stored a bot token", extra={"bot": loaded.bot})
