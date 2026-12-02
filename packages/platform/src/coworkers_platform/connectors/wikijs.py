"""The Wiki.js connector (D30, type ``docs``; R13): its settings, its MCP server, and its part
of the bootstrap (M12, M41), a full-access API key.

Wiki.js 2.5's API keys act as its first admin, whoever makes them, so there is no shared agent
account to make: every call comes through the key (S12), Wiki.js records writes as its first
admin, and the text of each write names the requester and the agent. The key has full access
because the server must see every page to check the requester's own rights on it (M11).

When no stored key works, the setup signs in as the tool's admin (``admin_login``, an email),
turns the API on (Wiki.js ships with it off) and makes a key named ``coworkers-platform``. It
changes nothing else in a company's Wiki.js (D39): no group, rule or user. A replaced key isn't
revoked. ``PUBLIC_GROUP`` names the group every employee is in.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
import psycopg
from coworkers_mcp_wikijs import RISKS, build_server
from pydantic_settings import SettingsConfigDict

from coworkers_platform.connectors.base import (
    Connector,
    ConnectorSettings,
    ConnectorSetupError,
    Setup,
)
from coworkers_platform.secrets import SecretsError, SecretsStore

log = logging.getLogger(__name__)

SECRET_NAME = "wikijs.token"  # noqa: S105 - the name; the value is in the secrets store
KEY_NAME = "coworkers-platform"
# Wiki.js's answers (HTTP 500) to a key it no longer takes, and with the API turned off.
KEY_REFUSED = ("API Key is invalid or was revoked", "API is disabled")
KEY_LIFETIME = "3y"  # Wiki.js's own choices are 30d to 3y; the setup makes a new one after


class WikijsSettings(ConnectorSettings):
    model_config = SettingsConfigDict(env_prefix="COWORKERS_WIKIJS__")
    ACCOUNTS_BY_EMAIL = True

    # The group every employee is in: what it may read counts as public, and an answer citing
    # anything else carries the restricted-source note (S22, D27). Unset: all restricted.
    public_group: str | None = None

    def server_options(self) -> dict[str, Any]:
        return {"public_group": self.public_group}


class WikijsSetupError(ConnectorSetupError):
    pass


async def _gql(client: httpx.AsyncClient, query: str, token: str | None = None, **v: Any) -> Any:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return await client.post("/graphql", json={"query": query, "variables": v}, headers=headers)


async def _credential_works(client: httpx.AsyncClient, key: str) -> bool:
    """Whether ``key`` is a full-access key Wiki.js still takes: listing API keys needs
    ``manage:api``. A revoked or expired key, or the API turned off, is a verdict; anything
    else isn't, so a hiccup never replaces a working key."""
    resp = await _gql(client, "{authentication{apiKeys{id}}}", key)
    if resp.status_code in (401, 403) or any(verdict in resp.text for verdict in KEY_REFUSED):
        return False
    if resp.status_code != 200:
        raise WikijsSetupError(f"Wiki.js couldn't check the key: HTTP {resp.status_code}")
    errors = resp.json().get("errors") or []
    if not errors:
        return True
    if any(e.get("message") == "Forbidden" for e in errors):  # a key without manage:api
        return False
    raise WikijsSetupError(f"Wiki.js couldn't check the key: {errors[0].get('message')}")


async def _new_credential(client: httpx.AsyncClient, cfg: WikijsSettings) -> str:
    """As the tool's admin: turn the API on and make a full-access key."""
    admin = cfg.admin()
    if admin is None:
        raise WikijsSetupError(cfg.unset("admin_login", "admin_password"))
    resp = await _gql(
        client,
        "mutation($u:String!,$p:String!){authentication{login(username:$u,password:$p,"
        'strategy:"local"){responseResult{succeeded message} jwt}}}',
        u=admin[0],
        p=admin[1],
    )
    resp.raise_for_status()
    login = ((resp.json().get("data") or {}).get("authentication") or {}).get("login") or {}
    jwt = login.get("jwt")
    if not jwt:
        raise WikijsSetupError("Wiki.js refused the admin's sign-in")
    for query, args in (
        (
            "mutation{authentication{setApiState(enabled:true){responseResult{succeeded message}}}}",
            {},
        ),
        (
            (
                "mutation($n:String!,$e:String!){authentication{createApiKey(name:$n,"
                "expiration:$e,fullAccess:true){responseResult{succeeded message} key}}}"
            ),
            {"n": KEY_NAME, "e": KEY_LIFETIME},
        ),
    ):
        resp = await _gql(client, query, jwt, **args)
        resp.raise_for_status()
        body = resp.json()
        if body.get("errors"):
            raise WikijsSetupError(f"Wiki.js refused the setup: {body['errors'][0]['message']}")
        found = body["data"]["authentication"]
    key = found["createApiKey"].get("key")
    if not key:
        raise WikijsSetupError("Wiki.js made no API key")
    log.info("made a Wiki.js API key", extra={"key": KEY_NAME})
    return key


async def ensure_wikijs_account(
    setup: Setup, cfg: WikijsSettings, *, transport: httpx.AsyncBaseTransport | None = None
) -> None:
    """Keep a stored key that works; otherwise make and store a new one."""
    settings = setup.settings
    if settings.secrets_key is None:
        raise WikijsSetupError("the secrets key is needed to keep the Wiki.js key")
    store = SecretsStore(settings.secrets_key.get_secret_value())
    url = settings.database_url.get_secret_value()
    async with (
        await psycopg.AsyncConnection.connect(url, autocommit=True) as conn,
        httpx.AsyncClient(base_url=cfg.base_url, timeout=30, transport=transport) as client,
    ):
        try:
            key = await store.get(conn, SECRET_NAME, kind="api_key")
        except SecretsError:
            log.warning("the Wiki.js key on file doesn't decrypt; replacing it")
            key = None
        if key is not None and await _credential_works(client, key):
            log.info("Wiki.js credential on file works")
            return
        key = await _new_credential(client, cfg)
        if not await _credential_works(client, key):
            raise WikijsSetupError("the new Wiki.js key doesn't work")
        await store.put(conn, SECRET_NAME, key, kind="api_key")
        log.info("stored the Wiki.js credential")


async def find_account(client: httpx.AsyncClient, email: str) -> str | None:
    """Wiki.js signs people in by email: a person's account is the one active user with exactly
    this email (D38), which only an admin can change. The MCP server checks that user's rights
    on every call (M11)."""

    async def query(text: str, **variables: Any) -> dict[str, Any]:
        resp = await client.post("/graphql", json={"query": text, "variables": variables})
        resp.raise_for_status()
        body = resp.json()
        if body.get("errors"):
            raise httpx.HTTPError(f"Wiki.js: {body['errors'][0].get('message')}")
        return body.get("data") or {}

    # Its search can't return isActive; the user itself can.
    # Wiki.js keeps emails in lower case, and its search is case-sensitive.
    found = await query("query($q:String!){users{search(query:$q){id email}}}", q=email.lower())
    users = [
        u
        for u in (found.get("users") or {}).get("search") or []
        if str(u.get("email", "")).lower() == email.lower()
    ]
    if len(users) != 1:
        return None
    one = await query("query($id:Int!){users{single(id:$id){isActive}}}", id=int(users[0]["id"]))
    active = ((one.get("users") or {}).get("single") or {}).get("isActive")
    return str(users[0]["email"]) if active else None


CONNECTOR = Connector(
    name="wikijs",
    type="docs",
    settings=WikijsSettings,
    secret=SECRET_NAME,
    server=build_server,
    ensure=ensure_wikijs_account,
    auth=("Authorization", "Bearer {}"),
    access="checked",
    risks=RISKS,
    find_account=find_account,
)
