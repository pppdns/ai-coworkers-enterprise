"""Signing in to Linear as an OAuth app (R19, D40): the platform's own app, and each bot's.

A stored app credential is JSON: ``client_id`` and ``client_secret``. The app swaps them for a
client-credentials token, which acts as the app itself (``actor=app``) and lasts 30 days;
``AppAuth`` keeps it until a day before it ends and gets a new one, also after a 401. Each app
always asks for the same scopes, since asking for others revokes its tokens in the workspace: the
platform's app only reads, a bot's app reads and writes. Anything that isn't such JSON is a
personal API key used as it is (the coding agents' read-only stdio mode).

R19b: from Linear's docs (https://linear.app/developers/oauth-2-0-authentication, "Client
credentials tokens"), not yet tried live: the form-encoded request with Basic auth, the answer's
``access_token`` and ``expires_in``, the 401 for an ended token, and that a new token leaves the
old ones working.
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
from collections.abc import AsyncGenerator, Callable, Generator
from dataclasses import dataclass

import httpx

READ = "read"  # the platform's app: it reads, and asks about people
WRITE = "read,write"  # a bot's app: its writes, and its own runs
RENEW_BEFORE = 86_400.0  # seconds before a token ends that a new one is got
DEFAULT_API = "https://api.linear.app"


class AuthError(Exception):
    """Linear refused the app's credential, or answered without a token."""


@dataclass(frozen=True)
class App:
    client_id: str
    client_secret: str

    def to_json(self) -> str:
        return json.dumps({"client_id": self.client_id, "client_secret": self.client_secret})


def parse(credential: str) -> App | None:
    """The app a stored credential names, or None for an API key."""
    try:
        raw = json.loads(credential)
    except ValueError:
        return None
    if not isinstance(raw, dict) or not raw.get("client_id") or not raw.get("client_secret"):
        return None
    return App(str(raw["client_id"]), str(raw["client_secret"]))


class AppAuth(httpx.Auth):
    """Client-credentials tokens for one app, kept and renewed; for async clients only."""

    def __init__(
        self,
        app: App,
        base_url: str,
        scope: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._app = app
        self._url = base_url.rstrip("/") + "/oauth/token"
        self._scope = scope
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
        pair = f"{self._app.client_id}:{self._app.client_secret}".encode()
        headers = {"Authorization": "Basic " + base64.b64encode(pair).decode()}
        form = {"grant_type": "client_credentials", "scope": self._scope}
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=20.0) as client:
                resp = await client.post(self._url, data=form, headers=headers)
        except httpx.HTTPError:
            raise AuthError("Linear didn't answer the sign-in; try again later") from None
        if resp.status_code != 200:  # the message never names the secret
            raise AuthError(
                f"Linear refused the app {self._app.client_id}'s credential ({resp.status_code})"
            )
        try:
            body = resp.json()
            return str(body["access_token"]), self._clock() + float(body["expires_in"])
        except KeyError, TypeError, ValueError:
            raise AuthError("Linear answered without a token") from None


class KeyAuth(httpx.Auth):
    """A personal API key, which Linear takes without ``Bearer``."""

    def __init__(self, key: str) -> None:
        self._key = key

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        request.headers["Authorization"] = self._key
        yield request


def auth_for(
    credential: str,
    base_url: str,
    scope: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.Auth:
    """The auth for a stored credential: an app's tokens with ``scope``, or the key itself."""
    app = parse(credential)
    return AppAuth(app, base_url, scope, transport=transport) if app else KeyAuth(credential)
