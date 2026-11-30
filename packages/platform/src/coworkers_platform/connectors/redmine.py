"""The Redmine connector (D30, type ``tickets``): its settings, its MCP server, and its part of
the bootstrap (MS2; M12, M41), the shared Redmine agent account and its API key.

``foo-agents`` is the account Redmine calls come through (S12). It's a Redmine admin, because
only an admin's key may act as another user (``X-Redmine-Switch-User``, S4); the MCP server
never acts as the account itself for a run (M4). Its API key goes to the secrets store. On every
start a key on file that still works is kept; otherwise the account is found or created as the
seed's admin, and its key stored again.
"""

from __future__ import annotations

import asyncio
import logging
import secrets as random
import time
from typing import Any

import httpx
import psycopg
from coworkers_mcp_redmine import build_server
from pydantic_settings import SettingsConfigDict

from coworkers_platform.connectors.base import (
    Connector,
    ConnectorSettings,
    ConnectorSetupError,
    Setup,
)
from coworkers_platform.secrets import SecretsError, SecretsStore

log = logging.getLogger(__name__)

AGENT_LOGIN = "foo-agents"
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


async def _key_works(client: httpx.AsyncClient, key: str) -> bool:
    resp = await client.get("/users/current.json", headers={"X-Redmine-API-Key": key})
    if resp.status_code == 401:
        return False
    if resp.status_code != 200:  # not a verdict on the key: don't replace it on a hiccup
        raise RedmineSetupError(f"Redmine couldn't check the key: HTTP {resp.status_code}")
    user = resp.json()["user"]
    return user.get("login") == AGENT_LOGIN and bool(user.get("admin"))


async def _agent_account(client: httpx.AsyncClient, auth: httpx.BasicAuth) -> dict[str, Any]:
    """Find ``foo-agents`` (active or not) or create it, and make sure it's an active admin."""
    found = await client.get("/users.json", params={"name": AGENT_LOGIN, "status": "*"}, auth=auth)
    if found.status_code == 401:
        raise RedmineSetupError("Redmine refused the admin password")
    found.raise_for_status()
    users = [u for u in found.json()["users"] if u["login"] == AGENT_LOGIN]
    if users:
        user = users[0]
        update = {"user": {"admin": True, "status": 1}}
        (await client.put(f"/users/{user['id']}.json", json=update, auth=auth)).raise_for_status()
        log.info("found the Redmine agent account", extra={"login": AGENT_LOGIN})
        return user
    body = {
        "user": {
            "login": AGENT_LOGIN,
            "firstname": "Foo",
            "lastname": "Agents",
            "mail": "foo-agents@foo.example",
            "password": random.token_urlsafe(24),  # never used: the account signs in by key
            "admin": True,
        }
    }
    created = await client.post("/users.json", json=body, auth=auth)
    if created.status_code != 201:
        raise RedmineSetupError(f"Redmine refused to create {AGENT_LOGIN}: {created.text[:300]}")
    log.info("created the Redmine agent account", extra={"login": AGENT_LOGIN})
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
        if key is not None and await _key_works(client, key):
            log.info("Redmine credential on file works")
            return
        if cfg.admin_password is None:
            raise RedmineSetupError("the Redmine admin password is needed to set up the account")
        auth = httpx.BasicAuth("admin", cfg.admin_password.get_secret_value())
        user = await _agent_account(client, auth)
        # An admin reads another user's API key here; Redmine makes one if there's none yet.
        shown = await client.get(f"/users/{user['id']}.json", auth=auth)
        shown.raise_for_status()
        key = shown.json()["user"].get("api_key")
        if not key or not await _key_works(client, key):
            raise RedmineSetupError(f"couldn't get a working API key for {AGENT_LOGIN}")
        await store.put(conn, SECRET_NAME, key, kind="api_key")
        log.info("stored the Redmine credential", extra={"login": AGENT_LOGIN})


CONNECTOR = Connector(
    name="redmine",
    type="tickets",
    settings=RedmineSettings,
    secret=SECRET_NAME,
    server=build_server,
    ensure=ensure_redmine_account,
    auth=("X-Redmine-API-Key", "{}"),
)
