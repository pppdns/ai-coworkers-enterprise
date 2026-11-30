"""The Gitea connector (D30, type ``git``): its settings, its MCP server, and its part of the
bootstrap (MS4; M12, M41), the shared Gitea agent account and its token.

``foo-agents`` is the account Gitea calls come through (S12). It's a Gitea admin, because only
an admin's token may act as another user (``Sudo``, S4); the MCP server never acts as the
account itself for a run (M4). Its token goes to the secrets store. On every start a token on
file that still works is kept; otherwise the account is found or created as the seed's admin,
given a fresh random password (Gitea makes tokens only for a user signed in as themselves), and
a new token is stored. The password is never kept. Older tokens aren't revoked, so another
database the same account works with (a test or eval run, a second checkout) keeps working.
"""

from __future__ import annotations

import asyncio
import logging
import secrets as random
import time

import httpx
import psycopg
from coworkers_mcp_gitea import build_server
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
ADMIN_LOGIN = "foo-admin"  # the seed's admin (README)
TOKEN_NAME = "coworkers-platform"  # noqa: S105 - the token's label, not a secret
SCOPES = ["write:repository", "write:issue", "read:organization", "read:user", "write:admin"]
SECRET_NAME = "gitea.token"  # noqa: S105 - the name; the value is in the secrets store


class GiteaSettings(ConnectorSettings):
    model_config = SettingsConfigDict(env_prefix="COWORKERS_GITEA__")


class GiteaSetupError(ConnectorSetupError):
    pass


async def _wait_ready(client: httpx.AsyncClient, within: float = 180.0) -> None:
    deadline = time.monotonic() + within
    while True:
        try:
            if (await client.get("/api/healthz")).status_code == 200:
                return
        except httpx.TransportError:
            pass
        if time.monotonic() > deadline:
            raise GiteaSetupError("Gitea didn't become ready")
        await asyncio.sleep(2)


async def _token_works(client: httpx.AsyncClient, token: str) -> bool:
    resp = await client.get("/api/v1/user", headers={"Authorization": f"token {token}"})
    if resp.status_code in (401, 403):
        return False
    if resp.status_code != 200:  # not a verdict on the token: don't replace it on a hiccup
        raise GiteaSetupError(f"Gitea couldn't check the token: HTTP {resp.status_code}")
    user = resp.json()
    return user.get("login") == AGENT_LOGIN and bool(user.get("is_admin"))


async def _agent_account(client: httpx.AsyncClient, auth: httpx.BasicAuth, password: str) -> None:
    """Find ``foo-agents`` or create it, as an active admin with ``password``."""
    found = await client.get(f"/api/v1/users/{AGENT_LOGIN}", auth=auth)
    if found.status_code == 401:
        raise GiteaSetupError("Gitea refused the admin password")
    if found.status_code == 404:
        body = {
            "username": AGENT_LOGIN,
            "email": "foo-agents@foo.example",
            "full_name": "Foo Agents",
            "password": password,
            "must_change_password": False,
        }
        created = await client.post("/api/v1/admin/users", json=body, auth=auth)
        if created.status_code != 201:
            raise GiteaSetupError(f"Gitea refused to create {AGENT_LOGIN}: {created.text[:300]}")
        log.info("created the Gitea agent account", extra={"login": AGENT_LOGIN})
    else:
        found.raise_for_status()
        log.info("found the Gitea agent account", extra={"login": AGENT_LOGIN})
    update = {
        "login_name": AGENT_LOGIN,
        "source_id": 0,
        "password": password,
        "must_change_password": False,
        "admin": True,
        "active": True,
        "prohibit_login": False,
    }
    resp = await client.patch(f"/api/v1/admin/users/{AGENT_LOGIN}", json=update, auth=auth)
    if resp.status_code != 200:
        raise GiteaSetupError(f"Gitea refused to update {AGENT_LOGIN}: {resp.text[:300]}")


async def _new_token(client: httpx.AsyncClient, password: str) -> str:
    auth = httpx.BasicAuth(AGENT_LOGIN, password)
    # Gitea wants a unique name per token; older ones stay, for other databases.
    resp = await client.post(
        f"/api/v1/users/{AGENT_LOGIN}/tokens",
        json={"name": f"{TOKEN_NAME}-{random.token_hex(4)}", "scopes": SCOPES},
        auth=auth,
    )
    if resp.status_code != 201:
        raise GiteaSetupError(f"Gitea refused to make a token: {resp.text[:300]}")
    return resp.json()["sha1"]


async def ensure_gitea_account(
    setup: Setup, cfg: GiteaSettings, *, transport: httpx.AsyncBaseTransport | None = None
) -> None:
    settings = setup.settings
    if settings.secrets_key is None:
        raise GiteaSetupError("the secrets key is needed to keep the Gitea token")
    store = SecretsStore(settings.secrets_key.get_secret_value())
    url = settings.database_url.get_secret_value()
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as conn,
        httpx.AsyncClient(base_url=cfg.base_url, timeout=20, transport=transport) as client,
    ):
        try:
            token = await store.get(conn, SECRET_NAME, kind="api_key")
        except SecretsError:
            log.warning("the Gitea token on file doesn't decrypt; replacing it")
            token = None
        await _wait_ready(client)
        if token is not None and await _token_works(client, token):
            log.info("Gitea credential on file works")
            return
        if cfg.admin_password is None:
            raise GiteaSetupError("the Gitea admin password is needed to set up the account")
        auth = httpx.BasicAuth(ADMIN_LOGIN, cfg.admin_password.get_secret_value())
        password = random.token_urlsafe(24)
        await _agent_account(client, auth, password)
        token = await _new_token(client, password)
        if not await _token_works(client, token):
            raise GiteaSetupError(f"couldn't get a working token for {AGENT_LOGIN}")
        await store.put(conn, SECRET_NAME, token, kind="api_key")
        log.info("stored the Gitea credential", extra={"login": AGENT_LOGIN})


CONNECTOR = Connector(
    name="gitea",
    type="git",
    settings=GiteaSettings,
    secret=SECRET_NAME,
    server=build_server,
    ensure=ensure_gitea_account,
    auth=("Authorization", "token {}"),
)
