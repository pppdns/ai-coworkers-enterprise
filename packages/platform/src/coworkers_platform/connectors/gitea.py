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
from typing import Any

import httpx
import psycopg
from coworkers_mcp_gitea import RISKS, build_server
from pydantic_settings import SettingsConfigDict

from coworkers_platform.connectors.base import (
    Connector,
    ConnectorSettings,
    ConnectorSetupError,
    Found,
    Setup,
)
from coworkers_platform.connectors.bots import group_ids
from coworkers_platform.secrets import SecretsError, SecretsStore

log = logging.getLogger(__name__)

TOKEN_NAME = "coworkers-platform"  # noqa: S105 - the token's label, not a secret
# write:organization keeps bots in their teams (D40).
SCOPES = [
    "write:repository",
    "write:issue",
    "write:organization",
    "read:user",
    "write:admin",
]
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
    if not (user.get("login") == login and bool(user.get("is_admin"))):
        return False
    # A token made before bots needed write:organization (R15) is replaced: an empty org
    # creation is refused for the scope first (403) and only then for its body (422).
    probe = await client.post("/api/v1/orgs", json={}, headers={"Authorization": f"token {token}"})
    return probe.status_code != 403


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


class GiteaBots:
    """A bot's own Gitea account and its teams, ``org/team`` (D40), as the shared account."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._c = client

    async def find(self, login: str, email: str) -> Found | None:
        resp = await self._c.get(f"/api/v1/users/{login}")
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        user = resp.json()
        return Found(str(user["id"]), user.get("email"), not user.get("prohibit_login"), login)

    async def create(self, login: str, email: str, name: str, groups: set[str]) -> Found:
        body = {
            "username": login,
            "email": email,
            "full_name": f"{name} (bot)",
            "password": random.token_urlsafe(24),  # never used: the platform acts as it (Sudo)
            "must_change_password": False,
            "send_notify": False,
        }
        resp = await self._c.post("/api/v1/admin/users", json=body)
        if resp.status_code != 201:
            raise GiteaSetupError(f"Gitea refused to create {login}: {resp.text[:300]}")
        found = Found(str(resp.json()["id"]), email, True, login)
        await self.set_groups(found, groups)
        return found

    async def _all(self, path: str, **headers: str) -> list[dict[str, Any]] | None:
        """Every page of a list, or None if Gitea has no such thing (404)."""
        rows: list[dict[str, Any]] = []
        for page in range(1, 1000):
            resp = await self._c.get(path, params={"limit": 50, "page": page}, headers=headers)
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            rows += resp.json()
            if len(resp.json()) < 50:
                break
        return rows

    async def groups(self, account: Found) -> set[str]:
        teams = await self._all("/api/v1/user/teams", Sudo=account.login) or []
        return {f"{t['organization']['username']}/{t['name']}" for t in teams}

    async def set_groups(self, account: Found, groups: set[str]) -> None:
        if bad := sorted(g for g in groups if g.count("/") != 1):
            raise GiteaSetupError(f"a Gitea team is org/team, not {', '.join(bad)} (BOT_GROUPS)")
        have = await self.groups(account)
        ids: dict[str, str] = {}
        for org in sorted({g.split("/")[0] for g in groups | have}):
            teams = await self._all(f"/api/v1/orgs/{org}/teams") or []
            ids |= {f"{org}/{t['name']}": str(t["id"]) for t in teams}
        group_ids(groups, ids, "gitea")  # every wanted team exists
        for team in sorted(groups - have):
            path = f"/api/v1/teams/{ids[team]}/members/{account.login}"
            (await self._c.put(path)).raise_for_status()
        for team in sorted(have - groups):
            path = f"/api/v1/teams/{ids[team]}/members/{account.login}"
            (await self._c.delete(path)).raise_for_status()

    async def set_active(self, account: Found, active: bool) -> None:
        body = {"login_name": account.login, "source_id": 0, "prohibit_login": not active}
        resp = await self._c.patch(f"/api/v1/admin/users/{account.login}", json=body)
        resp.raise_for_status()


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
    bots=GiteaBots,
)
