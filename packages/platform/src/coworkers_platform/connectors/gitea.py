"""The Gitea connector (D30, type ``git``): its settings, its MCP server, and its part of the
bootstrap (MS4; M12, M41), the shared Gitea agent account and its token.

The shared account (``account_login``) is the one Gitea calls come through (S12). It's a Gitea
admin, because only an admin's token may act as another user (``Sudo``, S4); the MCP server
never acts as the account itself for a run (M4). Its token goes to the secrets store. On every
start a token on file that still works is kept; otherwise the account is found or created as the
tool's admin (``admin_login``), given a fresh random password (Gitea makes tokens only for a
user signed in as themselves), and a new token is stored. The password is never kept. Older
tokens aren't revoked, so another database the same account works with (a test or eval run, a
second checkout) keeps working.
"""

from __future__ import annotations

import asyncio
import logging
import secrets as random
import time

import httpx
import psycopg
from coworkers_mcp_gitea import RISKS, build_server
from pydantic_settings import SettingsConfigDict

from coworkers_platform.connectors.base import (
    Connector,
    ConnectorSettings,
    ConnectorSetupError,
    Setup,
)
from coworkers_platform.secrets import SecretsError, SecretsStore

log = logging.getLogger(__name__)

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


async def _token_works(client: httpx.AsyncClient, token: str, login: str) -> bool:
    resp = await client.get("/api/v1/user", headers={"Authorization": f"token {token}"})
    if resp.status_code in (401, 403):
        return False
    if resp.status_code != 200:  # not a verdict on the token: don't replace it on a hiccup
        raise GiteaSetupError(f"Gitea couldn't check the token: HTTP {resp.status_code}")
    user = resp.json()
    return user.get("login") == login and bool(user.get("is_admin"))


async def _agent_account(
    client: httpx.AsyncClient, cfg: GiteaSettings, auth: httpx.BasicAuth, password: str
) -> None:
    """Find the shared account or create it, as an active admin with ``password``."""
    login = cfg.account_login
    found = await client.get(f"/api/v1/users/{login}", auth=auth)
    if found.status_code == 401:
        raise GiteaSetupError("Gitea refused the admin password")
    if found.status_code == 404:
        if not cfg.account_email:
            raise GiteaSetupError(cfg.unset("account_email"))
        body = {
            "username": login,
            "email": cfg.account_email,
            "full_name": cfg.account_name,
            "password": password,
            "must_change_password": False,
        }
        created = await client.post("/api/v1/admin/users", json=body, auth=auth)
        if created.status_code != 201:
            raise GiteaSetupError(f"Gitea refused to create {login}: {created.text[:300]}")
        log.info("created the Gitea agent account", extra={"login": login})
    else:
        found.raise_for_status()
        log.info("found the Gitea agent account", extra={"login": login})
    update = {
        "login_name": login,
        "source_id": 0,
        "password": password,
        "must_change_password": False,
        "admin": True,
        "active": True,
        "prohibit_login": False,
    }
    resp = await client.patch(f"/api/v1/admin/users/{login}", json=update, auth=auth)
    if resp.status_code != 200:
        raise GiteaSetupError(f"Gitea refused to update {login}: {resp.text[:300]}")


async def _new_token(client: httpx.AsyncClient, login: str, password: str) -> str:
    auth = httpx.BasicAuth(login, password)
    # Gitea wants a unique name per token; older ones stay, for other databases.
    resp = await client.post(
        f"/api/v1/users/{login}/tokens",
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
        login = cfg.account_login
        if token is not None and await _token_works(client, token, login):
            log.info("Gitea credential on file works")
            return
        if (admin := cfg.admin()) is None:
            raise GiteaSetupError(cfg.unset("admin_login", "admin_password"))
        password = random.token_urlsafe(24)
        await _agent_account(client, cfg, httpx.BasicAuth(*admin), password)
        token = await _new_token(client, login, password)
        if not await _token_works(client, token, login):
            raise GiteaSetupError(f"couldn't get a working token for {login}")
        await store.put(conn, SECRET_NAME, token, kind="api_key")
        log.info("stored the Gitea credential", extra={"login": login})


async def find_account(client: httpx.AsyncClient, email: str) -> str | None:
    """The username of the one Gitea user whose primary, verified email this is (D38). The admin
    search matches parts of addresses and lists secondary and unverified ones too, which a user
    can add themselves: matching those would let anyone claim another person's requests."""
    resp = await client.get("/api/v1/admin/emails/search", params={"q": email, "limit": 50})
    resp.raise_for_status()
    found = {
        e["username"]
        for e in resp.json()
        if str(e.get("email", "")).lower() == email.lower()
        and e.get("primary")
        and e.get("verified")
    }
    return found.pop() if len(found) == 1 else None


CONNECTOR = Connector(
    name="gitea",
    type="git",
    settings=GiteaSettings,
    secret=SECRET_NAME,
    server=build_server,
    ensure=ensure_gitea_account,
    auth=("Authorization", "token {}"),
    access="as_user",
    risks=RISKS,
    find_account=find_account,
)
