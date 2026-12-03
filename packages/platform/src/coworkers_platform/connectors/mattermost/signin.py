"""Signing people in to the web console through Mattermost (R16, D41): Mattermost is the OAuth
2.0 provider, and the console an OAuth app the bootstrap registers (``setup``).

The browser goes to Mattermost's ``/oauth/authorize`` at its public URL; Mattermost sends it
back with a code, which the platform exchanges at Mattermost's own URL for a token. The token
reads the person's username (their platform login, D38) and is then ended with a sign-out, so
the platform holds no Mattermost session of anyone's.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
from psycopg import AsyncConnection

from coworkers_platform.chat import ChatUnavailable
from coworkers_platform.connectors.mattermost.config import MattermostSettings
from coworkers_platform.secrets import SecretsStore

log = logging.getLogger(__name__)

# The console's OAuth app in Mattermost: its client ID and secret, kept by the bootstrap.
CONSOLE_CLIENT_SECRET = "mattermost.console_client"  # noqa: S105 - the name; the ID is in the store
CONSOLE_SECRET_SECRET = "mattermost.console_secret"  # noqa: S105 - the name; the value is in the store


@dataclass(frozen=True)
class MattermostSignIn:
    url: str  # where the platform reaches Mattermost
    public_url: str  # where browsers do
    client_id: str
    client_secret: str
    transport: httpx.AsyncBaseTransport | None = None

    def authorize_url(self, state: str, redirect_uri: str) -> str:
        query = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "state": state,
        }
        return f"{self.public_url.rstrip('/')}/oauth/authorize?{urlencode(query)}"

    async def login(self, code: str, redirect_uri: str) -> str | None:
        try:
            async with httpx.AsyncClient(
                base_url=self.url, timeout=20, transport=self.transport
            ) as client:
                return await self._login(client, code, redirect_uri)
        except (httpx.TransportError, ValueError) as e:  # ValueError: an answer that isn't JSON
            raise ChatUnavailable("Mattermost didn't answer the sign-in") from e

    async def _login(self, client: httpx.AsyncClient, code: str, redirect_uri: str) -> str | None:
        resp = await client.post(
            "/oauth/access_token",
            data={
                "grant_type": "authorization_code",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
            },
        )
        if resp.status_code >= 500:
            raise ChatUnavailable(f"Mattermost refused the sign-in: {resp.status_code}")
        if resp.status_code != 200 or not resp.json().get("access_token"):
            log.warning("Mattermost refused a sign-in code", extra={"status": resp.status_code})
            return None
        auth = {"Authorization": f"Bearer {resp.json()['access_token']}"}
        try:
            me = await client.get("/api/v4/users/me", headers=auth)
        finally:
            # End the token's session: the platform needs the login, not access as the person.
            out = await client.post("/api/v4/users/logout", headers=auth)
            if out.status_code != 200:
                log.warning("couldn't end a sign-in's Mattermost session")
        if me.status_code != 200:
            return None
        user = me.json()
        if user.get("is_bot") or user.get("delete_at"):
            return None
        return user.get("username") or None


async def load_sign_in(
    conn: AsyncConnection, store: SecretsStore, cfg: MattermostSettings
) -> MattermostSignIn | None:
    """The console's sign-in, with the OAuth app the bootstrap made, or ``None`` before it has."""
    client_id = await store.get(conn, CONSOLE_CLIENT_SECRET, kind="secret")
    client_secret = await store.get(conn, CONSOLE_SECRET_SECRET, kind="secret")
    if client_id is None or client_secret is None:
        log.warning("no OAuth app for the console in Mattermost yet; the bootstrap makes it")
        return None
    return MattermostSignIn(cfg.base_url, cfg.public_url or cfg.base_url, client_id, client_secret)
