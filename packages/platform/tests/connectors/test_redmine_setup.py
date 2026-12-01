"""The bootstrap's Redmine part, against a stubbed Redmine: it creates the agent account once,
keeps a key that works, and replaces one Redmine no longer accepts (M12, M41)."""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr

from coworkers_platform.connectors import Setup, catalog
from coworkers_platform.connectors.redmine import RedmineSettings, ensure_redmine_account
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings

pytestmark = pytest.mark.db

ADMIN_AUTH = "Basic " + base64.b64encode(b"sysadmin:admin-pass").decode()


@dataclass
class StubRedmine:
    users: dict[int, dict[str, Any]] = field(default_factory=dict)
    keys: dict[int, str] = field(default_factory=dict)
    requests: list[str] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.requests.append(f"{request.method} {path}")
        if path == "/":
            return httpx.Response(200)
        if path == "/users/current.json":
            key = request.headers.get("X-Redmine-API-Key")
            for uid, value in self.keys.items():
                if key == value:
                    return httpx.Response(200, json={"user": self.users[uid]})
            return httpx.Response(401)
        if request.headers.get("Authorization") != ADMIN_AUTH:  # everything else is the admin's
            return httpx.Response(401)
        if path == "/users.json" and request.method == "GET":
            return httpx.Response(200, json={"users": list(self.users.values())})
        if path == "/users.json" and request.method == "POST":
            uid = len(self.users) + 10
            body = json.loads(request.content)["user"]
            self.users[uid] = {"id": uid, "login": body["login"], "admin": body["admin"]}
            return httpx.Response(201, json={"user": self.users[uid]})
        uid = int(path.split("/")[2].removesuffix(".json"))
        if request.method == "PUT":
            return httpx.Response(204)
        key = self.keys.setdefault(uid, os.urandom(20).hex())  # made on first read, like Redmine
        return httpx.Response(200, json={"user": self.users[uid] | {"api_key": key}})


async def test_the_agent_account_is_made_once_and_its_key_kept(db_url: str) -> None:
    secrets_key = os.urandom(32).hex()
    settings = Settings(database_url=SecretStr(db_url), secrets_key=SecretStr(secrets_key))
    setup = Setup(settings, catalog(["redmine"]))
    cfg = RedmineSettings(
        enabled=True,
        url="http://redmine",
        admin_login="sysadmin",
        admin_password=SecretStr("admin-pass"),
        account_login="svc-agents",
        account_email="svc-agents@example.test",
    )
    redmine = StubRedmine()
    transport = httpx.MockTransport(redmine.handle)

    async def stored() -> str | None:
        async with AsyncConnectionPool(db_url, open=False) as pool, pool.connection() as conn:
            return await SecretsStore(secrets_key).get(conn, "redmine.api_key", kind="api_key")

    await ensure_redmine_account(setup, cfg, transport=transport)  # first start: creates it
    assert "POST /users.json" in redmine.requests
    [(uid, user)] = redmine.users.items()
    assert (user["login"], user["admin"]) == ("svc-agents", True)
    assert await stored() == redmine.keys[uid]

    redmine.requests.clear()
    await ensure_redmine_account(setup, cfg, transport=transport)  # next start: nothing to do
    assert redmine.requests == ["GET /", "GET /users/current.json"]

    redmine.keys.clear()  # Redmine no longer accepts the key on file (its key was reset)
    redmine.requests.clear()
    await ensure_redmine_account(setup, cfg, transport=transport)
    assert "POST /users.json" not in redmine.requests  # the account is found, not made again
    assert await stored() == redmine.keys[uid]
