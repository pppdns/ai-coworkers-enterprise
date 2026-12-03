"""The bootstrap's Linear part, against a stubbed Linear (R19a): it checks the platform app's
credential by getting a token, keeps it, keeps it on file once the operator removes it from the
environment, and refuses one Linear refuses or whose token acts as a person, never naming the
secret. A bot's app is checked the same way and known by its app user. A person is found by
email: exactly one active person, never an app."""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass, field
from urllib.parse import parse_qs

import httpx
import pytest
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr, ValidationError

from coworkers_platform.connectors import Setup, catalog
from coworkers_platform.connectors.linear import (
    LinearApps,
    LinearSettings,
    LinearSetupError,
    ensure_linear,
    find_account,
)
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings

NOW = 1_800_000_000.0


@dataclass
class StubLinear:
    """Apps by client id: each with its secret and whether its token acts as the app."""

    apps: dict[str, tuple[str, bool]] = field(default_factory=dict)
    people: list[dict] = field(default_factory=list)
    scopes: list[str] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            basic = request.headers["Authorization"].removeprefix("Basic ")
            client_id, secret = base64.b64decode(basic).decode().split(":", 1)
            if self.apps.get(client_id, ("", True))[0] != secret:
                return httpx.Response(400, json={"error": "invalid_client"})
            self.scopes.append(parse_qs(request.content.decode())["scope"][0])
            return httpx.Response(200, json={"access_token": f"t-{client_id}", "expires_in": 9e5})
        client_id = request.headers["Authorization"].removeprefix("Bearer t-")
        query = json.loads(request.content)["query"]
        if "viewer" in query:
            is_app = self.apps[client_id][1]
            viewer = {"id": f"u-{client_id}", "name": client_id, "displayName": client_id}
            return httpx.Response(200, json={"data": {"viewer": viewer | {"app": is_app}}})
        return httpx.Response(200, json={"data": {"users": {"nodes": self.people}}})


@pytest.mark.db
async def test_the_platform_apps_credential_is_checked_and_kept(db_url: str) -> None:
    linear = StubLinear({"11": ("s11", True), "12": ("s12", False)})
    transport = httpx.MockTransport(linear.handle)
    secrets_key = os.urandom(32).hex()
    settings = Settings(database_url=SecretStr(db_url), secrets_key=SecretStr(secrets_key))
    setup = Setup(settings, catalog(["linear"]))

    def cfg(client_id: str | None = None, secret: str | None = None) -> LinearSettings:
        return LinearSettings(
            enabled=True, client_id=client_id, client_secret=SecretStr(secret) if secret else None
        )

    async def stored() -> str | None:
        async with AsyncConnectionPool(db_url, open=False) as pool, pool.connection() as conn:
            return await SecretsStore(secrets_key).get(conn, "linear.app", kind="api_key")

    with pytest.raises(LinearSetupError, match=r"CLIENT_ID and .*CLIENT_SECRET must be set"):
        await ensure_linear(setup, cfg(), transport=transport, now=NOW)

    await ensure_linear(setup, cfg("11", "s11"), transport=transport, now=NOW)
    on_file = await stored()
    assert on_file is not None and json.loads(on_file)["client_id"] == "11"
    assert linear.scopes == ["read"]  # the platform's app only ever reads

    linear.scopes.clear()  # next start, the secret removed from the environment: kept
    await ensure_linear(setup, cfg(), transport=transport, now=NOW)
    assert await stored() == on_file
    assert linear.scopes == ["read"]

    for client_id, secret, error in [
        ("11", "wrong", "refused the app 11's credential"),
        ("12", "s12", "doesn't act as the app"),  # a token as a person would carry their access
    ]:
        with pytest.raises(LinearSetupError, match=error) as e:
            await ensure_linear(setup, cfg(client_id, secret), transport=transport, now=NOW)
        assert secret not in str(e.value)
    assert await stored() == on_file  # a refused credential never replaces the one on file


async def test_a_bots_app_is_known_by_its_app_user() -> None:
    linear = StubLinear({"21": ("s21", True)})
    apps = LinearApps(transport=httpx.MockTransport(linear.handle), now=NOW)
    found, credential = await apps.check(
        "triage-bot", {"client_id": "21", "client_secret": "s21"}, LinearSettings(enabled=True)
    )
    assert (found.id, found.login) == ("u-21", "21")
    assert json.loads(credential) == {"client_id": "21", "client_secret": "s21"}
    assert linear.scopes == ["read,write"]
    with pytest.raises(LinearSetupError, match="names the platform's own app"):
        await apps.check(
            "triage-bot",
            {"client_id": "21", "client_secret": "s21"},
            LinearSettings(enabled=True, client_id="21"),
        )
    with pytest.raises(LinearSetupError, match="needs client_id and client_secret"):
        await apps.check("triage-bot", {"client_id": "21"}, LinearSettings(enabled=True))


@pytest.mark.parametrize(
    ("people", "found"),
    [
        ([{"email": "Sam@Acme.test", "active": True, "app": False}], "Sam@Acme.test"),
        ([{"email": "sam@acme.test", "active": False, "app": False}], None),  # disabled
        ([{"email": "sam@acme.test", "active": True, "app": True}], None),  # an app, not them
        ([], None),
    ],
)
async def test_a_person_is_found_by_email_only_once(people: list[dict], found: str | None) -> None:
    linear = StubLinear(people=people)
    async with httpx.AsyncClient(
        base_url="https://api.linear.test",
        headers={"Authorization": "Bearer t-x"},
        transport=httpx.MockTransport(linear.handle),
    ) as client:
        assert await find_account(client, "sam@acme.test") == found


def test_matching_people_by_login_is_refused_at_load() -> None:
    with pytest.raises(ValidationError, match="Linear has no logins"):
        LinearSettings(enabled=True, match_by="login")
