"""The Redmine connector (D30, type ``tickets``): its settings, its MCP server, and its part of
the bootstrap (MS2; M12, M41), the shared Redmine agent account and its API key.

The shared account (``account_login``) is the one Redmine calls come through (S12). It's a
Redmine admin, because only an admin's key may act as another user (``X-Redmine-Switch-User``,
S4); the MCP server never acts as the account itself for a run (M4). Its API key goes to the
secrets store. On every start a key on file that still works is kept; otherwise the account is
found or created as the tool's admin (``admin_login``), and its key stored again.
"""

from __future__ import annotations

import asyncio
import logging
import secrets as random
import time
from typing import Any

import httpx
import psycopg
from coworkers_mcp_redmine import RISKS, build_server
from pydantic_settings import SettingsConfigDict

from coworkers_platform.connectors.base import (
    Connector,
    ConnectorSettings,
    ConnectorSetupError,
    Setup,
)
from coworkers_platform.identity import AccountError, Accounts, DirectoryError
from coworkers_platform.secrets import SecretsError, SecretsStore

log = logging.getLogger(__name__)

SECRET_NAME = "redmine.api_key"  # noqa: S105 - the name; the value is in the secrets store


class RedmineSettings(ConnectorSettings):
    model_config = SettingsConfigDict(env_prefix="COWORKERS_REDMINE__")


class RedmineSetupError(ConnectorSetupError):
    pass


async def _wait_ready(client: httpx.AsyncClient, within: float = 180.0) -> None:
    deadline = time.monotonic() + within
    while True:
        try:
            if (await client.get("/")).status_code < 500:
                return
        except httpx.TransportError:
            pass
        if time.monotonic() > deadline:
            raise RedmineSetupError("Redmine didn't become ready")
        await asyncio.sleep(2)


async def _key_works(client: httpx.AsyncClient, key: str, login: str) -> bool:
    resp = await client.get("/users/current.json", headers={"X-Redmine-API-Key": key})
    if resp.status_code == 401:
        return False
    if resp.status_code != 200:  # not a verdict on the key: don't replace it on a hiccup
        raise RedmineSetupError(f"Redmine couldn't check the key: HTTP {resp.status_code}")
    user = resp.json()["user"]
    return user.get("login") == login and bool(user.get("admin"))


async def _agent_account(
    client: httpx.AsyncClient, cfg: RedmineSettings, auth: httpx.BasicAuth
) -> dict[str, Any]:
    """Find the shared account (active or not) or create it, and make it an active admin."""
    login = cfg.account_login
    found = await client.get("/users.json", params={"name": login, "status": "*"}, auth=auth)
    if found.status_code == 401:
        raise RedmineSetupError("Redmine refused the admin password")
    found.raise_for_status()
    users = [u for u in found.json()["users"] if u["login"] == login]
    if users:
        user = users[0]
        update = {"user": {"admin": True, "status": 1}}
        (await client.put(f"/users/{user['id']}.json", json=update, auth=auth)).raise_for_status()
        log.info("found the Redmine agent account", extra={"login": login})
        return user
    if not cfg.account_email:
        raise RedmineSetupError(cfg.unset("account_email"))
    # Redmine wants a first and a last name; the last word of the display name is the last.
    first, _, last = cfg.account_name.rpartition(" ")
    body = {
        "user": {
            "login": login,
            "firstname": first or last,
            "lastname": last if first else "-",
            "mail": cfg.account_email,
            "password": random.token_urlsafe(24),  # never used: the account signs in by key
            "admin": True,
        }
    }
    created = await client.post("/users.json", json=body, auth=auth)
    if created.status_code != 201:
        raise RedmineSetupError(f"Redmine refused to create {login}: {created.text[:300]}")
    log.info("created the Redmine agent account", extra={"login": login})
    return created.json()["user"]


async def ensure_redmine_account(
    setup: Setup, cfg: RedmineSettings, *, transport: httpx.AsyncBaseTransport | None = None
) -> None:
    settings = setup.settings
    if settings.secrets_key is None:
        raise RedmineSetupError("the secrets key is needed to keep the Redmine API key")
    store = SecretsStore(settings.secrets_key.get_secret_value())
    url = settings.database_url.get_secret_value()
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as conn,
        httpx.AsyncClient(base_url=cfg.base_url, timeout=20, transport=transport) as client,
    ):
        try:
            key = await store.get(conn, SECRET_NAME, kind="api_key")
        except SecretsError:
            log.warning("the Redmine key on file doesn't decrypt; replacing it")
            key = None
        await _wait_ready(client)
        login = cfg.account_login
        if key is not None and await _key_works(client, key, login):
            log.info("Redmine credential on file works")
            return
        if (admin := cfg.admin()) is None:
            raise RedmineSetupError(cfg.unset("admin_login", "admin_password"))
        auth = httpx.BasicAuth(*admin)
        user = await _agent_account(client, cfg, auth)
        # An admin reads another user's API key here; Redmine makes one if there's none yet.
        shown = await client.get(f"/users/{user['id']}.json", auth=auth)
        shown.raise_for_status()
        key = shown.json()["user"].get("api_key")
        if not key or not await _key_works(client, key, login):
            raise RedmineSetupError(f"couldn't get a working API key for {login}")
        await store.put(conn, SECRET_NAME, key, kind="api_key")
        log.info("stored the Redmine credential", extra={"login": login})


async def find_account(client: httpx.AsyncClient, email: str) -> str | None:
    """The login of the one active Redmine user with this email (D38). Redmine's ``name``
    filter also matches logins and names, so only an exact email counts."""
    resp = await client.get("/users.json", params={"name": email, "limit": 100})
    resp.raise_for_status()
    found = {
        u["login"] for u in resp.json()["users"] if str(u.get("mail", "")).lower() == email.lower()
    }
    return found.pop() if len(found) == 1 else None


class RedmineDirectory:
    """People's teams from Redmine's groups (D33): a group's name is a team's id. A person with
    no Redmine account, or a locked one, is in no team."""

    def __init__(self, client: httpx.AsyncClient, accounts: Accounts) -> None:
        self._client, self._accounts = client, accounts

    async def teams_of(self, login: str) -> frozenset[str]:
        try:
            account = await self._accounts.account("redmine", login)
            if account is None:
                return frozenset()
            user_id = await self._user_id(account)
            if user_id is None:
                return frozenset()
            resp = await self._client.get(f"/users/{user_id}.json", params={"include": "groups"})
            resp.raise_for_status()
            return frozenset(g["name"] for g in resp.json()["user"].get("groups") or [])
        # Anything but a clear answer is an error, never "no teams" by accident (D33).
        except (AccountError, httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            raise DirectoryError(f"Redmine didn't answer: {type(e).__name__}") from e

    async def _user_id(self, account: str) -> int | None:
        """The active user with exactly this login (a locked one counts as in no team). The
        ``name`` filter also matches parts of logins, names and emails, so every page is read."""
        offset = 0
        while True:
            params = {"name": account, "limit": 100, "offset": offset}
            resp = await self._client.get("/users.json", params=params)
            resp.raise_for_status()
            body = resp.json()
            for u in body["users"]:
                if u["login"] == account:
                    return u["id"]
            offset += len(body["users"])
            if not body["users"] or offset >= body.get("total_count", 0):
                return None

    async def aclose(self) -> None:
        await self._client.aclose()


CONNECTOR = Connector(
    name="redmine",
    type="tickets",
    settings=RedmineSettings,
    secret=SECRET_NAME,
    server=build_server,
    ensure=ensure_redmine_account,
    auth=("X-Redmine-API-Key", "{}"),
    access="as_user",
    risks=RISKS,
    find_account=find_account,
    directory=RedmineDirectory,
)
