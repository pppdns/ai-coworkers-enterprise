"""The bootstrap's BookStack part (MS4; M12, M41): the shared BookStack agent account and its
API token.

``foo-agents`` is the account BookStack calls come through (S12). It has the Admin role,
because the server must see every object to check the requester's own permissions on it (M11).
BookStack has no API to create tokens, so this signs in to BookStack's web UI as the seed's
admin and uses its form, which shows the new secret once. The same session reaches the API
for reads (BookStack accepts its session cookie there), so no admin token is ever made. On every start a token
on file that still works is kept; a replaced one isn't revoked.
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets as random
import time
from typing import Any
from urllib.parse import urlsplit

import httpx
import psycopg

from foo_platform.secrets import SecretsError, SecretsStore
from foo_platform.settings import Settings
from foo_platform.tool_gateway import BOOKSTACK_SECRET as SECRET_NAME

log = logging.getLogger(__name__)

AGENT_EMAIL = "foo-agents@foo.example"
ADMIN_EMAIL = "admin@foo.example"  # the seed's admin (README)
TOKEN_NAME = "foo-platform"  # noqa: S105 - the token's label, not a secret
_CSRF_INPUT = re.compile(r'name="_token" value="([^"]+)"')
_READONLY = re.compile(r'<input[^>]*readonly="readonly"[^>]*value="([^"]*)"', re.DOTALL)


class BookStackSetupError(Exception):
    pass


async def _wait_ready(client: httpx.AsyncClient, within: float = 180.0) -> None:
    deadline = time.monotonic() + within
    while True:
        try:
            if (await client.get("/login")).status_code == 200:
                return
        except httpx.TransportError:
            pass
        if time.monotonic() > deadline:
            raise BookStackSetupError("BookStack didn't become ready")
        await asyncio.sleep(2)


async def _token_works(client: httpx.AsyncClient, token: str) -> bool:
    # Listing roles needs an admin's permission, so a token that can is the agent account's.
    # BookStack prefers a session cookie to the token, even a guest's from the login page.
    client.cookies.clear()
    resp = await client.get("/api/roles", headers={"Authorization": f"Token {token}"})
    if resp.status_code in (401, 403):
        return False
    if resp.status_code != 200:
        raise BookStackSetupError(f"BookStack couldn't check the token: HTTP {resp.status_code}")
    return True


def _csrf(page: str) -> str:
    found = _CSRF_INPUT.search(page)
    if not found:
        raise BookStackSetupError("BookStack's page had no CSRF token; has its layout changed?")
    return found.group(1)


async def _sign_in(client: httpx.AsyncClient, password: str) -> None:
    """Sign in as the seed's admin.
    Redirects aren't followed: they name BookStack's public URL, which the stack's network
    can't reach."""
    form = await client.get("/login")
    resp = await client.post(
        "/login",
        data={"_token": _csrf(form.text), "email": ADMIN_EMAIL, "password": password},
    )
    if resp.status_code != 302 or urlsplit(resp.headers.get("location", "")).path == "/login":
        raise BookStackSetupError("BookStack refused the admin password")


async def _agent_account(client: httpx.AsyncClient) -> int:
    """Find ``foo-agents`` or create it, with the Admin role; returns its user ID. Reads use the
    API through the session; writes use BookStack's forms, because its API takes only reads
    with a session cookie."""
    roles = (await client.get("/api/roles")).json().get("data") or []
    admin = [r["id"] for r in roles if r.get("display_name") == "Admin"]
    if not admin:
        raise BookStackSetupError("BookStack has no Admin role")

    async def find() -> int | None:
        found = await client.get("/api/users", params={"filter[email]": AGENT_EMAIL})
        found.raise_for_status()
        users: list[dict[str, Any]] = [
            u for u in found.json().get("data") or [] if u.get("email") == AGENT_EMAIL
        ]
        return users[0]["id"] if users else None

    fields = {
        "name": "Foo Agents",
        "email": AGENT_EMAIL,
        "roles[0]": "0",
        f"roles[{admin[0]}]": str(admin[0]),
    }
    uid = await find()
    if uid is not None:
        form = await client.get(f"/settings/users/{uid}")
        await client.post(
            f"/settings/users/{uid}",
            data=fields | {"_token": _csrf(form.text), "_method": "PUT"},
        )
        log.info("found the BookStack agent account", extra={"email": AGENT_EMAIL})
        return uid
    form = await client.get("/settings/users/create")
    password = random.token_urlsafe(24)  # never used: the account signs in by token
    await client.post(
        "/settings/users/create",
        data=fields
        | {"_token": _csrf(form.text), "password": password, "password-confirm": password},
    )
    uid = await find()
    if uid is None:
        raise BookStackSetupError(f"BookStack didn't create {AGENT_EMAIL}")
    log.info("created the BookStack agent account", extra={"email": AGENT_EMAIL})
    return uid


async def _new_token(client: httpx.AsyncClient, uid: int) -> str:
    """A token for ``uid`` through BookStack's form; the page after it shows the secret once."""
    form = await client.get(f"/api-tokens/{uid}/create")
    form.raise_for_status()
    resp = await client.post(
        f"/api-tokens/{uid}/create",
        data={"_token": _csrf(form.text), "name": TOKEN_NAME, "expires_at": ""},
    )
    if not resp.is_redirect:
        raise BookStackSetupError(f"BookStack refused to make a token: HTTP {resp.status_code}")
    shown = await client.get(urlsplit(resp.headers["location"]).path)
    token_id = re.search(r'name="token_id"[^>]*value="([^"]+)"', shown.text, re.DOTALL)
    values = [v for v in _READONLY.findall(shown.text) if v]
    if not token_id or len(values) < 2:
        raise BookStackSetupError("BookStack didn't show the new token; has its layout changed?")
    secret = next(v for v in values if v != token_id.group(1))
    return f"{token_id.group(1)}:{secret}"


async def ensure_bookstack_account(
    settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
) -> None:
    if not settings.bookstack_url:
        log.info("no BookStack configured; skipping its agent account")
        return
    if settings.secrets_key is None:
        raise BookStackSetupError("the secrets key is needed to keep the BookStack token")
    store = SecretsStore(settings.secrets_key.get_secret_value())
    url = settings.database_url.get_secret_value()
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as conn,
        httpx.AsyncClient(
            base_url=settings.bookstack_url, timeout=30, transport=transport, follow_redirects=False
        ) as client,
    ):
        try:
            token = await store.get(conn, SECRET_NAME, kind="api_key")
        except SecretsError:
            log.warning("the BookStack token on file doesn't decrypt; replacing it")
            token = None
        await _wait_ready(client)
        if token is not None and await _token_works(client, token):
            log.info("BookStack credential on file works")
            return
        if settings.bookstack_admin_password is None:
            raise BookStackSetupError("the BookStack admin password is needed for the account")
        await _sign_in(client, settings.bookstack_admin_password.get_secret_value())
        uid = await _agent_account(client)
        token = await _new_token(client, uid)
        if not await _token_works(client, token):
            raise BookStackSetupError("couldn't get a working token for the agent account")
        await store.put(conn, SECRET_NAME, token, kind="api_key")
        log.info("stored the BookStack credential", extra={"email": AGENT_EMAIL})
