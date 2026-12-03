"""Signing in to GitHub as an app (R19, D40): the platform's own app, and each bot's.

A stored app credential is JSON: ``app_id``, ``private_key`` (PEM) and ``installation_id``. The
app signs a short JWT with its key and swaps it for an installation token, which lasts an hour;
``AppAuth`` keeps it until a few minutes before it ends and gets a new one, also after a 401.
Anything that isn't such JSON is a token used as it is (a personal access token, for the
coding agents' read-only stdio mode).

R19b: the token exchange and its answer's fields (``token``, ``expires_at``) are from GitHub's
docs (https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/
generating-an-installation-access-token-for-a-github-app), not yet tried live.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncGenerator, Callable, Generator
from dataclasses import dataclass
from datetime import datetime

import httpx
import jwt

API_VERSION = "2022-11-28"
HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": API_VERSION}
RENEW_BEFORE = 300.0  # seconds before an installation token ends that a new one is got


class AuthError(Exception):
    """GitHub refused the app's key, or answered without a token."""


@dataclass(frozen=True)
class App:
    app_id: str
    private_key: str
    installation_id: str | None = None

    def to_json(self) -> str:
        return json.dumps(
            {
                "app_id": self.app_id,
                "private_key": self.private_key,
                "installation_id": self.installation_id,
            }
        )


def parse(credential: str) -> App | None:
    """The app a stored credential names, or None for a plain token."""
    try:
        raw = json.loads(credential)
    except ValueError:
        return None
    if not isinstance(raw, dict) or not raw.get("app_id") or not raw.get("private_key"):
        return None
    # A key pasted into an env file often has its line breaks written as \n.
    key = str(raw["private_key"]).replace("\\n", "\n")
    found = raw.get("installation_id")
    return App(str(raw["app_id"]), key, str(found) if found else None)


def app_jwt(app: App, now: float) -> str:
    """The app's own JWT: ten minutes at most, its start a minute back for clock drift."""
    claims = {"iat": int(now) - 60, "exp": int(now) + 540, "iss": app.app_id}
    try:
        return jwt.encode(claims, app.private_key, algorithm="RS256")
    except jwt.PyJWTError, ValueError, TypeError:  # the message never names the key
        raise AuthError(f"the GitHub app {app.app_id}'s key isn't an RSA private key") from None


class AppAuth(httpx.Auth):
    """Installation tokens for one app, kept and renewed; for async clients only."""

    def __init__(
        self,
        app: App,
        base_url: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if app.installation_id is None:
            raise AuthError(f"the GitHub app {app.app_id} has no installation on file")
        self._app = app
        self._base = base_url.rstrip("/")
        self._transport = transport
        self._clock = clock
        self._token: str | None = None
        self._ends = 0.0
        self._lock = asyncio.Lock()

    def sync_auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        raise RuntimeError("AppAuth works with async clients only")

    async def async_auth_flow(
        self, request: httpx.Request
    ) -> AsyncGenerator[httpx.Request, httpx.Response]:
        request.headers["Authorization"] = f"Bearer {await self.token()}"
        response = yield request
        if response.status_code == 401:  # revoked or ended early: one new token, one retry
            request.headers["Authorization"] = f"Bearer {await self.token(renew=True)}"
            yield request

    async def token(self, *, renew: bool = False) -> str:
        async with self._lock:
            if renew or self._token is None or self._clock() > self._ends - RENEW_BEFORE:
                self._token, self._ends = await self._exchange()
            return self._token

    async def _exchange(self) -> tuple[str, float]:
        path = f"/app/installations/{self._app.installation_id}/access_tokens"
        headers = HEADERS | {"Authorization": f"Bearer {app_jwt(self._app, self._clock())}"}
        async with httpx.AsyncClient(transport=self._transport, timeout=20.0) as client:
            resp = await client.post(self._base + path, headers=headers)
        if resp.status_code != 201:
            raise AuthError(f"GitHub refused the app {self._app.app_id}'s key ({resp.status_code})")
        body = resp.json()
        try:
            ends = datetime.fromisoformat(body["expires_at"]).timestamp()
            return str(body["token"]), ends
        except KeyError, TypeError, ValueError:
            raise AuthError("GitHub answered without a token") from None


class TokenAuth(httpx.Auth):
    """A token used as it is."""

    def __init__(self, token: str) -> None:
        self._header = f"Bearer {token}"

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        request.headers["Authorization"] = self._header
        yield request


def auth_for(
    credential: str, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> httpx.Auth:
    """The auth for a stored credential: an app's installation tokens, or the token itself."""
    app = parse(credential)
    return AppAuth(app, base_url, transport=transport) if app else TokenAuth(credential)
