"""The BookStack connector (D30, type ``docs``): its settings, its MCP server, and its part of
the bootstrap (MS4; M12, M41), the shared BookStack agent account and its API token, and comment
permissions for Editors, every employee's role.

The shared account, known to BookStack by its email (``account_email``), is the one BookStack
calls come through (S12). It has the Admin role, because the server must see every object to
check the requester's own permissions on it (M11). BookStack has no API to create tokens, so
this signs in to BookStack's web UI as the tool's admin (``admin_login``, an email) and uses
its form, which shows the new secret once. The same session reaches the API
for reads (BookStack accepts its session cookie there), so no admin token is ever made. A token
on file is kept while it works as an admin's; BookStack has no way to ask whose it is, so a
changed ``account_email`` takes effect only once that token stops working. On every start a token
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
from coworkers_mcp_bookstack import build_server
from pydantic_settings import SettingsConfigDict

from coworkers_platform.connectors.base import (
    Connector,
    ConnectorSettings,
    ConnectorSetupError,
    Setup,
)
from coworkers_platform.secrets import SecretsError, SecretsStore

log = logging.getLogger(__name__)

TOKEN_NAME = "coworkers-platform"  # noqa: S105 - the token's label, not a secret
EDITOR_ROLE = "Editor"  # every employee's role in the seed
# BookStack's own default Editor role has these; the seed's doesn't.
COMMENT_PERMISSIONS = ("comment-create-all", "comment-update-own", "comment-delete-own")
_CSRF_INPUT = re.compile(r'name="_token" value="([^"]+)"')
_READONLY = re.compile(r'<input[^>]*readonly="readonly"[^>]*value="([^"]*)"', re.DOTALL)
SECRET_NAME = "bookstack.token"  # noqa: S105 - the name; the value is <id>:<secret>


class BookStackSettings(ConnectorSettings):
    model_config = SettingsConfigDict(env_prefix="COWORKERS_BOOKSTACK__")


class BookStackSetupError(ConnectorSetupError):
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


async def _sign_in(client: httpx.AsyncClient, email: str, password: str) -> None:
    """Sign in as the tool's admin.
    Redirects aren't followed: they name BookStack's public URL, which the stack's network
    can't reach."""
    form = await client.get("/login")
    resp = await client.post(
        "/login",
        data={"_token": _csrf(form.text), "email": email, "password": password},
    )
    if resp.status_code != 302 or urlsplit(resp.headers.get("location", "")).path == "/login":
        raise BookStackSetupError("BookStack refused the admin password")


async def _agent_account(client: httpx.AsyncClient, name: str, email: str) -> int:
    """Find the shared account by ``email`` or create it, with the Admin role; returns its
    user ID. Reads use the
    API through the session; writes use BookStack's forms, because its API takes only reads
    with a session cookie."""
    roles = (await client.get("/api/roles")).json().get("data") or []
    admin = [r["id"] for r in roles if r.get("display_name") == "Admin"]
    if not admin:
        raise BookStackSetupError("BookStack has no Admin role")

    async def find() -> int | None:
        found = await client.get("/api/users", params={"filter[email]": email})
        found.raise_for_status()
        users: list[dict[str, Any]] = [
            u for u in found.json().get("data") or [] if u.get("email") == email
        ]
        return users[0]["id"] if users else None

    fields = {
        "name": name,
        "email": email,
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
        log.info("found the BookStack agent account", extra={"email": email})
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
        raise BookStackSetupError(f"BookStack didn't create {email}")
    log.info("created the BookStack agent account", extra={"email": email})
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
    setup: Setup, cfg: BookStackSettings, *, transport: httpx.AsyncBaseTransport | None = None
) -> None:
    settings = setup.settings
    if settings.secrets_key is None:
        raise BookStackSetupError("the secrets key is needed to keep the BookStack token")
    store = SecretsStore(settings.secrets_key.get_secret_value())
    url = settings.database_url.get_secret_value()
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as conn,
        httpx.AsyncClient(
            base_url=cfg.base_url, timeout=30, transport=transport, follow_redirects=False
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
        else:
            admin = cfg.admin()
            if admin is None or not cfg.account_email:
                raise BookStackSetupError(
                    cfg.unset("admin_login", "admin_password", "account_email")
                )
            await _sign_in(client, *admin)
            uid = await _agent_account(client, cfg.account_name, cfg.account_email)
            token = await _new_token(client, uid)
            if not await _token_works(client, token):
                raise BookStackSetupError("couldn't get a working token for the agent account")
            await store.put(conn, SECRET_NAME, token, kind="api_key")
            log.info("stored the BookStack credential", extra={"email": cfg.account_email})
        try:
            await editors_may_comment(client, token)
        except BookStackSetupError, httpx.HTTPError:
            # The credential works, so BookStack's tools do; only comments are refused.
            log.exception("couldn't let Editors comment; agents can't comment for employees")


async def editors_may_comment(client: httpx.AsyncClient, token: str) -> None:
    """Add BookStack's default comment permissions to the Editor role, every employee's; the
    seed gives them to Admin alone. The BookStack server comments for someone only if their own
    role may (D4), so without them no employee could ask an agent for a comment. BookStack
    replaces a role's whole list on update, so the role's own permissions are sent back too."""
    client.cookies.clear()  # BookStack prefers a session cookie to the token
    auth = {"Authorization": f"Token {token}"}
    roles = (await client.get("/api/roles", headers=auth)).raise_for_status().json()
    editor = [r["id"] for r in roles.get("data") or [] if r.get("display_name") == EDITOR_ROLE]
    if not editor:
        raise BookStackSetupError(f"BookStack has no {EDITOR_ROLE} role")
    path = f"/api/roles/{editor[0]}"
    have = set((await client.get(path, headers=auth)).raise_for_status().json()["permissions"])
    missing = [p for p in COMMENT_PERMISSIONS if p not in have]
    if not missing:
        return
    resp = await client.put(path, headers=auth, json={"permissions": sorted(have | {*missing})})
    resp.raise_for_status()
    log.info("let Editors comment", extra={"permissions": missing})


async def find_account(client: httpx.AsyncClient, email: str) -> str | None:
    """BookStack has no usernames: a person's account is their user's email, as BookStack has it
    (D38). The MCP server checks that user's permissions on every call (M11)."""
    resp = await client.get("/api/users", params={"filter[email]": email})
    resp.raise_for_status()
    found = {
        str(u["email"])
        for u in resp.json().get("data") or []
        if str(u.get("email", "")).lower() == email.lower()
    }
    return found.pop() if len(found) == 1 else None


CONNECTOR = Connector(
    name="bookstack",
    type="docs",
    settings=BookStackSettings,
    secret=SECRET_NAME,
    server=build_server,
    ensure=ensure_bookstack_account,
    auth=("Authorization", "Token {}"),
    access="checked",
    find_account=find_account,
)
