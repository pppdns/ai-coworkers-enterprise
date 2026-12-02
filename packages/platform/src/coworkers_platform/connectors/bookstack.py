"""The BookStack connector (D30, type ``docs``): its settings, its MCP server, and its part of
the bootstrap (MS4; M12, M41), the shared BookStack agent account and its API token. It changes
no role in a company's BookStack (R12); ``PUBLIC_ROLE`` names the role everyone has.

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
from typing import Any, ClassVar
from urllib.parse import urlsplit

import httpx
import psycopg
from coworkers_mcp_bookstack import RISKS, build_server
from pydantic_settings import SettingsConfigDict

from coworkers_platform.connectors.base import (
    Connector,
    ConnectorSettings,
    ConnectorSetupError,
    Found,
    Setup,
)
from coworkers_platform.connectors.bots import group_ids
from coworkers_platform.secrets import SecretsError, SecretsStore

log = logging.getLogger(__name__)

TOKEN_NAME = "coworkers-platform"  # noqa: S105 - the token's label, not a secret
_CSRF_INPUT = re.compile(r'name="_token" value="([^"]+)"')
_READONLY = re.compile(r'<input[^>]*readonly="readonly"[^>]*value="([^"]*)"', re.DOTALL)
SECRET_NAME = "bookstack.token"  # noqa: S105 - the name; the value is <id>:<secret>


class BookStackSettings(ConnectorSettings):
    model_config = SettingsConfigDict(env_prefix="COWORKERS_BOOKSTACK__")
    ACCOUNTS_BY_EMAIL = True

    # The role every employee has: what it may view counts as public, and an answer citing
    # anything else carries the restricted-source note (S22, D27).
    public_role: str = "Editor"

    def server_options(self) -> dict[str, Any]:
        return {"public_role": self.public_role}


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


async def _new_token(client: httpx.AsyncClient, uid: int, name: str = TOKEN_NAME) -> str:
    """A token for ``uid`` through BookStack's form; the page after it shows the secret once."""
    form = await client.get(f"/api-tokens/{uid}/create")
    form.raise_for_status()
    resp = await client.post(
        f"/api-tokens/{uid}/create",
        data={"_token": _csrf(form.text), "name": name, "expires_at": ""},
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


async def _bot_token_works(base_url: str, token: str) -> bool:
    """Whether a bot's token reads through the API: any user with API access may list books."""
    async with httpx.AsyncClient(base_url=base_url, timeout=30) as client:
        resp = await client.get(
            "/api/books", params={"count": 1}, headers={"Authorization": f"Token {token}"}
        )
    if resp.status_code in (401, 403):
        return False
    if resp.status_code != 200:
        raise BookStackSetupError(
            f"BookStack couldn't check a bot's token: HTTP {resp.status_code}"
        )
    return True


class BookStackBots:
    """A bot's own BookStack user, known by its email, and its roles (D40), as the shared
    account. It has no password, so nobody signs in as it; BookStack can't disable a user, so
    a bot dropped from the setting is deleted, and its comments stay under its name.

    Its writes are its own (R15c): the server writes with an API token the admin makes for it
    through BookStack's form, which BookStack gives only to a role with "Access system API". The
    operator names such a role in the bot's ``BOT_GROUPS``; the platform changes no role."""

    kind: ClassVar[str] = "api_key"

    def __init__(self, client: httpx.AsyncClient, *, token_name: str = TOKEN_NAME) -> None:
        self._c = client
        self._token_name = token_name

    async def credential(self, account: Found, have: str | None, cfg: ConnectorSettings) -> str:
        base = str(self._c.base_url).rstrip("/")
        if have is not None and await _bot_token_works(base, have):
            return have
        admin = cfg.admin()
        if admin is None:
            raise BookStackSetupError(cfg.unset("admin_login", "admin_password"))
        # BookStack makes a token for anyone, but refuses it on use without API access: check
        # first, or every start would leave another dead token.
        if not await self._has_api_access(account):
            raise BookStackSetupError(
                f"{account.email} has no API access in BookStack; give it a role with "
                "'Access system API' in BOT_GROUPS"
            )
        async with httpx.AsyncClient(base_url=base, timeout=30, follow_redirects=False) as web:
            await _sign_in(web, *admin)
            token = await _new_token(web, int(account.id), self._token_name)
        if not await _bot_token_works(base, token):
            raise BookStackSetupError(f"the new token for {account.email} doesn't work")
        return token

    async def _has_api_access(self, account: Found) -> bool:
        user = await self._c.get(f"/api/users/{account.id}")
        user.raise_for_status()
        for role in user.json().get("roles") or []:
            resp = await self._c.get(f"/api/roles/{role['id']}")
            resp.raise_for_status()
            if "access-api" in (resp.json().get("permissions") or []):
                return True
        return False

    async def find(self, login: str, email: str) -> Found | None:
        resp = await self._c.get("/api/users", params={"filter[email]": email})
        resp.raise_for_status()
        users = [
            u for u in resp.json().get("data") or [] if str(u["email"]).lower() == email.lower()
        ]
        return Found(str(users[0]["id"]), users[0]["email"], True) if users else None

    async def _role_ids(self, roles: set[str]) -> list[int]:
        resp = await self._c.get("/api/roles", params={"count": 500})
        resp.raise_for_status()
        ids = {r["display_name"]: str(r["id"]) for r in resp.json()["data"]}
        return [int(i) for i in group_ids(roles, ids, "bookstack")]

    async def create(self, login: str, email: str, name: str, groups: set[str]) -> Found:
        body = {
            "name": f"{name} (bot)",
            "email": email,
            "roles": await self._role_ids(groups),
            "send_invite": False,
        }
        resp = await self._c.post("/api/users", json=body)
        if resp.status_code != 200:
            raise BookStackSetupError(f"BookStack refused to create {email}: {resp.text[:300]}")
        return Found(str(resp.json()["id"]), email, True)

    async def groups(self, account: Found) -> set[str]:
        resp = await self._c.get(f"/api/users/{account.id}")
        resp.raise_for_status()
        return {r["display_name"] for r in resp.json().get("roles") or []}

    async def set_groups(self, account: Found, groups: set[str]) -> None:
        body = {"roles": await self._role_ids(groups)}
        (await self._c.put(f"/api/users/{account.id}", json=body)).raise_for_status()

    async def set_active(self, account: Found, active: bool) -> None:
        if not active:
            (await self._c.delete(f"/api/users/{account.id}")).raise_for_status()


CONNECTOR = Connector(
    name="bookstack",
    type="docs",
    settings=BookStackSettings,
    secret=SECRET_NAME,
    server=build_server,
    ensure=ensure_bookstack_account,
    auth=("Authorization", "Token {}"),
    access="checked",
    risks=RISKS,
    find_account=find_account,
    bots=BookStackBots,
    writes_as_bot=True,
)
