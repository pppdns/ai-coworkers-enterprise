"""The Linear connector (D30, type ``tickets``, R19): its settings, its MCP server, and its part
of the bootstrap (M12, M41).

Linear can't act as another user, so the connector is ``checked`` (D42): the platform reads
through its own Linear OAuth app, and the server decides from each requester's teams what they
may see. Each bot is an OAuth app of its own (D40), which the operator makes and gives its
teams; every write is a bot's. Apps sign in with client credentials, as themselves
(``actor=app``). The bootstrap only checks the apps' credentials and keeps them in the secrets
store; it changes nothing in Linear (D39).

A person's Linear account is found by their chat account's email, or named by email in
``ACCOUNTS`` (D38); Linear has no logins to match.

R19b: built from Linear's schema and docs, not yet tried against Linear; see
docs/connectors/linear.md.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar, Literal, Self

import httpx
import psycopg
from coworkers_mcp_linear import RISKS, build_server, queries
from coworkers_mcp_linear.auth import READ, WRITE, App, AppAuth, AuthError, auth_for, parse
from pydantic import SecretStr, model_validator
from pydantic_settings import SettingsConfigDict

from coworkers_platform.connectors.base import (
    Connector,
    ConnectorSetupError,
    Found,
    HostedSettings,
    Setup,
)
from coworkers_platform.secrets import SecretsError, SecretsStore

log = logging.getLogger(__name__)

SECRET_NAME = "linear.app"  # noqa: S105 - the name; the value is in the secrets store


class LinearSettings(HostedSettings):
    model_config = SettingsConfigDict(env_prefix="COWORKERS_LINEAR__")
    REQUIRED = ("url",)

    url: str | None = "https://api.linear.app"
    public_url: str | None = "https://linear.app"
    # The platform's own OAuth app, with client credentials on, read only by the bootstrap
    # (D39).
    client_id: str | None = None
    client_secret: SecretStr | None = None
    match_by: Literal["email", "login"] = "email"

    @model_validator(mode="after")
    def _no_login_matching(self) -> Self:
        if self.enabled and self.match_by == "login":
            raise ValueError(
                f"{self.env('match_by')}=login: Linear has no logins; use email, or name "
                "people's Linear emails in ACCOUNTS"
            )
        return self


class LinearSetupError(ConnectorSetupError):
    pass


async def _viewer(
    base_url: str,
    app: App,
    scope: str,
    transport: httpx.AsyncBaseTransport | None,
    now: float,
) -> dict[str, Any]:
    """The app's own user in the workspace, once it has got a token with ``scope``.

    R19b: that a client-credentials token's ``viewer`` is the app's user (its schema
    description), and that the token belongs to the workspace the app was made in; from
    Linear's docs, not yet tried live."""
    auth = AppAuth(app, base_url, scope, transport=transport, clock=lambda: now)
    try:
        async with httpx.AsyncClient(
            base_url=base_url, auth=auth, timeout=20, transport=transport
        ) as client:
            resp = await client.post("/graphql", json={"query": queries.VIEWER})
    except AuthError as e:
        raise LinearSetupError(str(e)) from None
    if resp.status_code != 200:
        raise LinearSetupError(
            f"Linear answered HTTP {resp.status_code} about the app {app.client_id}"
        )
    try:
        viewer = resp.json()["data"]["viewer"]
        found = {"id": str(viewer["id"]), "name": str(viewer["displayName"] or viewer["name"])}
        is_app = viewer["app"] is True
    except KeyError, TypeError, ValueError:
        raise LinearSetupError("Linear answered without the app's user") from None
    if not is_app:  # a token that acts as a person would give that person's access
        raise LinearSetupError(f"the Linear app {app.client_id}'s token doesn't act as the app")
    return found


async def ensure_linear(
    setup: Setup,
    cfg: LinearSettings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    now: float | None = None,
) -> None:
    """Keep the platform app's credential: from ``CLIENT_ID`` and ``CLIENT_SECRET`` when
    they're set (checked), else the one on file while it still gives tokens. Between starts the
    operator may remove the secret from the environment (D39)."""
    settings = setup.settings
    if settings.secrets_key is None:
        raise LinearSetupError("the secrets key is needed to keep the Linear app's credential")
    clock = time.time() if now is None else now
    store = SecretsStore(settings.secrets_key.get_secret_value())
    url = settings.database_url.get_secret_value()
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        try:
            stored = await store.get(conn, SECRET_NAME, kind="api_key")
        except SecretsError:
            log.warning("the Linear app's credential on file doesn't decrypt")
            stored = None
        if cfg.client_id and cfg.client_secret:
            given = App(cfg.client_id, cfg.client_secret.get_secret_value())
        elif stored is not None and (on_file := parse(stored)) is not None:
            given = on_file
        else:
            raise LinearSetupError(cfg.unset("client_id", "client_secret"))
        viewer = await _viewer(cfg.base_url, given, READ, transport, clock)
        if given.to_json() != stored:
            await store.put(conn, SECRET_NAME, given.to_json(), kind="api_key")
            log.info("stored the Linear app's credential", extra={"app": viewer["name"]})
        else:
            log.info("Linear app's credential on file works", extra={"app": viewer["name"]})


@dataclass(frozen=True)
class LinearApps:
    """Each bot's own Linear OAuth app (D40, R19): ``BOT_APPS`` gives its ``client_id`` and
    ``client_secret``; its credential is checked by getting a token. The teams it may reach are
    the app's team access, which a workspace admin sets in Linear."""

    kind: ClassVar[str] = "api_key"
    transport: httpx.AsyncBaseTransport | None = None
    now: float | None = None

    async def check(
        self, bot: str, given: Mapping[str, str], cfg: HostedSettings
    ) -> tuple[Found, str]:
        if not given.get("client_id") or not given.get("client_secret"):
            raise LinearSetupError(f"BOT_APPS for {bot} needs client_id and client_secret")
        if isinstance(cfg, LinearSettings) and given["client_id"] == cfg.client_id:
            # Its scopes differ, and Linear revokes an app's tokens when they change.
            raise LinearSetupError(f"BOT_APPS for {bot} names the platform's own app")
        app = App(given["client_id"], given["client_secret"])
        clock = time.time() if self.now is None else self.now
        viewer = await _viewer(cfg.base_url, app, WRITE, self.transport, clock)
        return Found(viewer["id"], None, True, viewer["name"]), app.to_json()


async def find_account(client: httpx.AsyncClient, email: str) -> str | None:
    """A person's Linear account by their email: exactly one active person (not an app), known
    by the email Linear has, which the server finds them by on each call.

    R19b: that an app's token sees people's emails (``User.email`` is non-null in the schema),
    and that the platform's app sees every team it's given, private ones included."""
    resp = await client.post(
        "/graphql", json={"query": queries.PERSON, "variables": {"email": email}}
    )
    resp.raise_for_status()
    nodes = resp.json()["data"]["users"]["nodes"]
    found = [u for u in nodes if u.get("active") and not u.get("app")]
    return str(found[0]["email"]) if len(found) == 1 else None


CONNECTOR = Connector(
    name="linear",
    type="tickets",
    settings=LinearSettings,
    secret=SECRET_NAME,
    server=build_server,
    ensure=ensure_linear,
    auth=("Authorization", "Bearer {}"),
    access="checked",
    risks=RISKS,
    find_account=find_account,
    writes_as_bot=True,
    bot_apps=LinearApps(),
    client_auth=lambda credential, base_url: auth_for(credential, base_url, READ),
)
