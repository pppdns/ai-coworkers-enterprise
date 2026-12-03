"""The bootstrap's GitHub part, against a stubbed GitHub (R19a): it finds the platform app's
installation and keeps its key, keeps the key on file once the operator removes it from the
environment, and refuses an app that isn't installed or whose key GitHub refuses, never
naming the key. A bot's app is checked the same way and known by its bot user's login."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr, ValidationError

from coworkers_platform.connectors import Setup, catalog
from coworkers_platform.connectors.github import (
    GithubApps,
    GithubSettings,
    GithubSetupError,
    ensure_github,
)
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings

NOW = 1_800_000_000.0
ORG = "acme"


def _key() -> tuple[rsa.RSAPrivateKey, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return key, pem


@dataclass
class StubGitHub:
    """Apps by id: each with its key, its slug and its installation on the org, if any."""

    apps: dict[str, tuple[rsa.RSAPrivateKey, str, int | None]] = field(default_factory=dict)
    requests: list[str] = field(default_factory=list)

    def _app(self, request: httpx.Request) -> str | None:
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        iss = jwt.decode(token, options={"verify_signature": False})["iss"]
        if iss not in self.apps:
            return None
        try:
            jwt.decode(
                token,
                self.apps[iss][0].public_key(),
                algorithms=["RS256"],
                options={"verify_exp": False, "verify_iat": False},
            )
        except jwt.InvalidTokenError:
            return None
        return iss

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.requests.append(f"{request.method} {path}")
        app = self._app(request)
        if app is None:
            return httpx.Response(401, json={"message": "A JSON web token could not be decoded"})
        _, slug, installation = self.apps[app]
        if path == f"/orgs/{ORG}/installation":
            if installation is None:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(200, json={"id": installation, "app_id": int(app)})
        if path == "/app":
            return httpx.Response(200, json={"id": int(app), "slug": slug})
        if path == f"/app/installations/{installation}/access_tokens":
            ends = datetime.fromtimestamp(NOW + 3600, UTC).isoformat()
            return httpx.Response(201, json={"token": f"ghs_{app}", "expires_at": ends})
        return httpx.Response(404, json={"message": "Not Found"})


@pytest.mark.db
async def test_the_platform_apps_key_is_checked_and_kept(db_url: str) -> None:
    key, pem = _key()
    github = StubGitHub({"11": (key, "coworkers", 99)})
    transport = httpx.MockTransport(github.handle)
    secrets_key = os.urandom(32).hex()
    settings = Settings(database_url=SecretStr(db_url), secrets_key=SecretStr(secrets_key))
    setup = Setup(settings, catalog(["github"]))

    def cfg(app_id: str | None = None, app_key: SecretStr | None = None) -> GithubSettings:
        return GithubSettings(enabled=True, org=ORG, app_id=app_id, app_key=app_key)

    async def stored() -> str | None:
        async with AsyncConnectionPool(db_url, open=False) as pool, pool.connection() as conn:
            return await SecretsStore(secrets_key).get(conn, "github.app", kind="api_key")

    with pytest.raises(GithubSetupError, match=r"APP_ID and .*APP_KEY must be set"):
        await ensure_github(setup, cfg(), transport=transport, now=NOW)

    # An env file's one-line key, its line breaks written as \n.
    given = cfg(app_id="11", app_key=SecretStr(pem.replace("\n", "\\n")))
    await ensure_github(setup, given, transport=transport, now=NOW)
    on_file = await stored()
    assert on_file is not None and '"installation_id": "99"' in on_file

    github.requests.clear()  # next start, the key removed from the environment: kept
    await ensure_github(setup, cfg(), transport=transport, now=NOW)
    assert await stored() == on_file
    assert "POST /app/installations/99/access_tokens" in github.requests

    other, other_pem = _key()  # a key GitHub doesn't know, and an app not on the org
    github.apps["12"] = (other, "elsewhere", None)
    for app_id, pem_given, error in [
        ("11", other_pem, "refused the app 11's key"),
        ("12", other_pem, "isn't installed on acme"),
        ("11", "-----BEGIN PRIVATE KEY-----\nnot a key\n-----END PRIVATE KEY-----", "isn't an RSA"),
    ]:
        with pytest.raises(GithubSetupError, match=error) as e:
            await ensure_github(
                setup,
                cfg(app_id=app_id, app_key=SecretStr(pem_given)),
                transport=transport,
                now=NOW,
            )
        assert "PRIVATE KEY" not in str(e.value)
    assert await stored() == on_file  # a refused key never replaces the one on file


async def test_a_bots_app_is_known_by_its_bot_user() -> None:
    key, pem = _key()
    github = StubGitHub({"21": (key, "triage-bot-acme", 5)})
    apps = GithubApps(transport=httpx.MockTransport(github.handle), now=NOW)
    found, credential = await apps.check(
        "triage-bot", {"app_id": "21", "private_key": pem}, GithubSettings(enabled=True, org=ORG)
    )
    assert (found.id, found.login, found.active) == ("21", "triage-bot-acme[bot]", True)
    assert '"installation_id": "5"' in credential
    with pytest.raises(GithubSetupError, match="isn't an RSA private key"):  # skipped, no crash
        await apps.check(
            "triage-bot",
            {"app_id": "21", "private_key": "x"},
            GithubSettings(enabled=True, org=ORG),
        )
    with pytest.raises(GithubSetupError, match="needs app_id and private_key"):
        await apps.check("triage-bot", {"app_id": "21"}, GithubSettings(enabled=True, org=ORG))


def test_matching_people_by_email_is_refused_at_load() -> None:
    with pytest.raises(ValidationError, match="GitHub hides most emails"):
        GithubSettings(enabled=True, org=ORG, match_by="email")
    assert GithubSettings(enabled=True, org=ORG).match_by == "login"
