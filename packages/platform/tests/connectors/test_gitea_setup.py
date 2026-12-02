"""The bootstrap's Gitea part, against a stubbed Gitea: it creates the agent account once, keeps
a token that works, and replaces one Gitea no longer accepts without making the account again
(M12, M41)."""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass, field

import httpx
import pytest
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr

from coworkers_platform.connectors import Setup, catalog
from coworkers_platform.connectors.gitea import GiteaSettings, ensure_gitea_account
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings

pytestmark = pytest.mark.db

ADMIN, ACCOUNT = "sysadmin", "svc-agents"  # set, not defaults: the settings are what's used


def _basic(header: str) -> tuple[str, str]:
    user, _, password = base64.b64decode(header.removeprefix("Basic ")).decode().partition(":")
    return user, password


@dataclass
class StubGitea:
    exists: bool = False
    admin: bool = False
    password: str | None = None
    tokens: set[str] = field(default_factory=set)
    unscoped: set[str] = field(default_factory=set)  # tokens without write:organization
    requests: list[str] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        self.requests.append(f"{method} {path}")
        auth = request.headers.get("Authorization", "")
        if path == "/api/healthz":
            return httpx.Response(200, json={"version": "1.24.7"})
        if path == "/api/v1/user":
            token = auth.removeprefix("token ")
            if token in self.tokens:
                return httpx.Response(200, json={"login": ACCOUNT, "is_admin": self.admin})
            return httpx.Response(401)
        if path == "/api/v1/orgs" and method == "POST":  # the scope probe: an empty org
            scoped = auth.removeprefix("token ") in self.tokens - self.unscoped
            return httpx.Response(422 if scoped else 403)
        if path == f"/api/v1/users/{ACCOUNT}" and method == "GET":
            return httpx.Response(200 if self.exists else 404, json={})
        if path.startswith("/api/v1/admin/") and _basic(auth) != (ADMIN, "admin-pass"):
            return httpx.Response(401)
        if path == "/api/v1/admin/users" and method == "POST":
            self.exists = True
            return httpx.Response(201, json={})
        if path == f"/api/v1/admin/users/{ACCOUNT}":
            body = json.loads(request.content)
            self.admin, self.password = body["admin"], body["password"]
            return httpx.Response(200, json={})
        if path.startswith(f"/api/v1/users/{ACCOUNT}/tokens"):
            if _basic(auth) != (ACCOUNT, self.password):
                return httpx.Response(401)
            token = os.urandom(20).hex()
            self.tokens.add(token)
            return httpx.Response(201, json={"sha1": token})
        return httpx.Response(404)


async def test_the_agent_account_is_made_once_and_its_token_kept(db_url: str) -> None:
    secrets_key = os.urandom(32).hex()
    settings = Settings(database_url=SecretStr(db_url), secrets_key=SecretStr(secrets_key))
    setup = Setup(settings, catalog(["gitea"]))
    cfg = GiteaSettings(
        enabled=True,
        url="http://gitea",
        admin_login=ADMIN,
        admin_password=SecretStr("admin-pass"),
        account_login=ACCOUNT,
        account_email="svc-agents@example.test",
    )
    gitea = StubGitea()
    transport = httpx.MockTransport(gitea.handle)

    async def stored() -> str | None:
        async with AsyncConnectionPool(db_url, open=False) as pool, pool.connection() as conn:
            return await SecretsStore(secrets_key).get(conn, "gitea.token", kind="api_key")

    await ensure_gitea_account(setup, cfg, transport=transport)  # first start: creates it
    assert "POST /api/v1/admin/users" in gitea.requests and gitea.admin
    assert await stored() in gitea.tokens

    gitea.requests.clear()
    await ensure_gitea_account(setup, cfg, transport=transport)  # next start: nothing to do
    assert gitea.requests == ["GET /api/healthz", "GET /api/v1/user", "POST /api/v1/orgs"]

    gitea.unscoped |= gitea.tokens  # a token from before bots needed write:organization
    await ensure_gitea_account(setup, cfg, transport=transport)
    assert await stored() in gitea.tokens - gitea.unscoped  # replaced

    gitea.tokens.clear()  # Gitea no longer accepts the token on file
    gitea.requests.clear()
    await ensure_gitea_account(setup, cfg, transport=transport)
    assert "POST /api/v1/admin/users" not in gitea.requests  # found, not made again
    assert await stored() in gitea.tokens
