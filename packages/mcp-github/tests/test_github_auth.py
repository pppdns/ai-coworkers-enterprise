"""Signing in as a GitHub App (R19a): the app's JWT is signed with its key and swapped for an
installation token, which is kept until shortly before it ends and got again after a 401."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import jwt
import pytest
from coworkers_mcp_github.auth import RENEW_BEFORE, App, AppAuth, AuthError, auth_for, parse
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode()
APP = App("42", PEM, "7")


class GitHub:
    """Installation tokens, numbered, each an hour long; the API answers 401 to an old one."""

    def __init__(self) -> None:
        self.now = 1_800_000_000.0
        self.issued = 0
        self.revoked: set[str] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/app/installations/7/access_tokens":
            claims = jwt.decode(
                request.headers["Authorization"].removeprefix("Bearer "),
                KEY.public_key(),
                algorithms=["RS256"],
                options={"verify_exp": False, "verify_iat": False},
            )
            assert claims["iss"] == "42" and claims["exp"] - claims["iat"] <= 600
            self.issued += 1
            ends = datetime.fromtimestamp(self.now + 3600, UTC).isoformat()
            return httpx.Response(201, json={"token": f"ghs_{self.issued}", "expires_at": ends})
        token = request.headers["Authorization"].removeprefix("Bearer ")
        return httpx.Response(401 if token in self.revoked else 200, json={"token": token})


async def _get(auth: httpx.Auth, github: GitHub) -> str:
    async with httpx.AsyncClient(transport=httpx.MockTransport(github), auth=auth) as client:
        return (await client.get("https://api.github.test/repos/a/b")).json()["token"]


async def test_an_installation_token_is_kept_then_renewed() -> None:
    github = GitHub()
    auth = AppAuth(
        APP,
        "https://api.github.test",
        transport=httpx.MockTransport(github),
        clock=lambda: github.now,
    )
    assert await _get(auth, github) == "ghs_1"
    github.now += 3600 - RENEW_BEFORE - 1
    assert await _get(auth, github) == "ghs_1"  # still good: no new token
    github.now += 2
    assert await _get(auth, github) == "ghs_2"  # about to end: a new one
    github.revoked.add("ghs_2")
    assert await _get(auth, github) == "ghs_3"  # refused early: a new one, the call retried


async def test_a_refused_key_is_an_error_naming_the_app_only() -> None:
    refuse = httpx.MockTransport(lambda _: httpx.Response(401, json={"message": "bad"}))
    auth = AppAuth(APP, "https://api.github.test", transport=refuse)
    with pytest.raises(AuthError, match="refused the app 42's key") as e:
        await auth.token()
    assert "PRIVATE KEY" not in str(e.value)


@pytest.mark.parametrize(
    ("credential", "app"),
    [
        (APP.to_json(), True),
        (json.dumps({"app_id": 42, "private_key": PEM.replace("\n", "\\n")}), True),
        ("ghp_plain-token", False),
        (json.dumps({"token": "x"}), False),
    ],
)
def test_a_stored_credential_is_an_app_or_a_token(credential: str, app: bool) -> None:
    found = parse(credential)
    assert (found is not None) is app
    if found is not None:
        assert found.private_key.startswith("-----BEGIN PRIVATE KEY-----\n")
    else:
        assert type(auth_for(credential, "https://api.github.test")).__name__ == "TokenAuth"
