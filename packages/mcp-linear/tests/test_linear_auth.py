"""Signing in to Linear as an app (R19a): its client id and secret are swapped for a
client-credentials token, kept until a day before it ends and got again after a 401; a refusal
names the app, never its secret."""

from __future__ import annotations

import json

import httpx
import pytest
from coworkers_mcp_linear.auth import RENEW_BEFORE, App, AppAuth, AuthError, auth_for, parse

APP = App("app-1", "app-1-secret")
DAYS_30 = 2_592_000


class Linear:
    """Tokens, numbered, each 30 days long; the API answers 401 to a revoked one."""

    def __init__(self) -> None:
        self.now = 1_800_000_000.0
        self.issued = 0
        self.revoked: set[str] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            assert request.headers["Content-Type"] == "application/x-www-form-urlencoded"
            assert request.headers["Authorization"].startswith("Basic ")
            self.issued += 1
            return httpx.Response(
                200, json={"access_token": f"lin_{self.issued}", "expires_in": DAYS_30}
            )
        token = request.headers["Authorization"].removeprefix("Bearer ")
        return httpx.Response(401 if token in self.revoked else 200, json={"token": token})


async def _get(auth: httpx.Auth, linear: Linear) -> str:
    async with httpx.AsyncClient(transport=httpx.MockTransport(linear), auth=auth) as client:
        return (await client.post("https://api.linear.test/graphql")).json()["token"]


async def test_a_token_is_kept_then_renewed() -> None:
    linear = Linear()
    auth = AppAuth(
        APP,
        "https://api.linear.test",
        "read",
        transport=httpx.MockTransport(linear),
        clock=lambda: linear.now,
    )
    assert await _get(auth, linear) == "lin_1"
    linear.now += DAYS_30 - RENEW_BEFORE - 1
    assert await _get(auth, linear) == "lin_1"  # still good: no new token
    linear.now += 2
    assert await _get(auth, linear) == "lin_2"  # about to end: a new one
    linear.revoked.add("lin_2")
    assert await _get(auth, linear) == "lin_3"  # refused early: a new one, the call retried


async def test_a_refused_credential_is_an_error_naming_the_app_only() -> None:
    refuse = httpx.MockTransport(lambda _: httpx.Response(400, json={"error": "invalid_client"}))
    auth = AppAuth(APP, "https://api.linear.test", "read", transport=refuse)
    with pytest.raises(AuthError, match="refused the app app-1's credential") as e:
        await auth.token()
    assert "secret" not in str(e.value)


@pytest.mark.parametrize(
    ("credential", "app"),
    [
        (APP.to_json(), True),
        (json.dumps({"client_id": "a"}), False),
        ("lin_api_plainkey", False),
    ],
)
def test_a_stored_credential_is_an_app_or_a_key(credential: str, app: bool) -> None:
    assert (parse(credential) is not None) is app
    if not app:
        assert type(auth_for(credential, "https://api.linear.test", "read")).__name__ == "KeyAuth"
