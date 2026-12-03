"""The GitHub connector (D30, type ``git``, R19): its settings, its MCP server, and its part of
the bootstrap (M12, M41).

GitHub can't act as another user, so the connector is ``checked`` (D42): the platform reads
through its own GitHub App, installed on the organisation by the operator, and the server asks
GitHub for each requester's role before it acts. Each bot is an app of its own (D40), which the
operator makes, installs and gives its repos; every write is a bot's. The bootstrap only checks
the apps' keys, finds their installations and keeps them in the secrets store; it changes
nothing in GitHub (D39).

GitHub hides most people's emails, so a person's GitHub login comes from ``ACCOUNTS`` or, where
chat logins are GitHub logins, ``MATCH_BY=login`` (D38); matching by email is refused.

R19b: built from GitHub's docs, not yet tried against GitHub; see docs/connectors/github.md.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, ClassVar, Literal, Self

import httpx
import psycopg
from coworkers_mcp_github import RISKS, build_server
from coworkers_mcp_github.auth import HEADERS, App, AppAuth, AuthError, app_jwt, auth_for, parse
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

SECRET_NAME = "github.app"  # noqa: S105 - the name; the value is in the secrets store


class GithubSettings(HostedSettings):
    model_config = SettingsConfigDict(env_prefix="COWORKERS_GITHUB__")
    REQUIRED = ("url", "org")

    url: str | None = (
        "https://api.github.com"  # a GitHub Enterprise Server's is https://host/api/v3
    )
    public_url: str | None = "https://github.com"
    org: str | None = None  # the organisation the platform's app is installed on
    # The platform's own GitHub App, read only by the bootstrap (D39); its key is PEM, its line
    # breaks written as \n where an env file needs one line.
    app_id: str | None = None
    app_key: SecretStr | None = None
    match_by: Literal["email", "login"] = "login"

    @model_validator(mode="after")
    def _no_email_matching(self) -> Self:
        if self.enabled and self.match_by == "email":
            raise ValueError(
                f"{self.env('match_by')}=email: GitHub hides most emails; use login, or name "
                "people's GitHub logins in ACCOUNTS"
            )
        return self

    def server_options(self) -> dict[str, Any]:
        return {"org": self.org}


class GithubSetupError(ConnectorSetupError):
    pass


async def _installation(
    client: httpx.AsyncClient, app: App, org: str, now: float
) -> tuple[str, str]:
    """The app's installation on ``org`` and the app's slug, asked as the app itself (its JWT).

    R19b: ``GET /orgs/{org}/installation`` and ``GET /app`` with the app's JWT, from GitHub's
    docs; not yet tried live."""
    try:
        headers = HEADERS | {"Authorization": f"Bearer {app_jwt(app, now)}"}
    except AuthError as e:
        raise GithubSetupError(str(e)) from None
    found = await client.get(f"/orgs/{org}/installation", headers=headers)
    if found.status_code == 404:
        raise GithubSetupError(f"the GitHub app {app.app_id} isn't installed on {org}")
    _ok(found, app)
    me = await client.get("/app", headers=headers)
    _ok(me, app)
    try:
        return str(found.json()["id"]), str(me.json()["slug"])
    except KeyError, TypeError, ValueError:
        raise GithubSetupError("GitHub answered without the app's installation or name") from None


def _ok(resp: httpx.Response, app: App) -> None:
    if resp.status_code == 401:
        raise GithubSetupError(f"GitHub refused the app {app.app_id}'s key")
    if resp.status_code != 200:
        raise GithubSetupError(
            f"GitHub answered HTTP {resp.status_code} about the app {app.app_id}"
        )


async def _checked(
    base_url: str,
    app: App,
    org: str,
    transport: httpx.AsyncBaseTransport | None,
    now: float,
) -> tuple[App, str]:
    """The app with its installation on ``org``, once it has given a token; and its slug."""
    async with httpx.AsyncClient(base_url=base_url, timeout=20, transport=transport) as client:
        installation, slug = await _installation(client, app, org, now)
    found = App(app.app_id, app.private_key, installation)
    try:
        await AppAuth(found, base_url, transport=transport, clock=lambda: now).token()
    except AuthError as e:
        raise GithubSetupError(str(e)) from None
    return found, slug


async def ensure_github(
    setup: Setup,
    cfg: GithubSettings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    now: float | None = None,
) -> None:
    """Keep the platform app's credential: from ``APP_ID`` and ``APP_KEY`` when they're set
    (checked, with its installation found), else the one on file while it still gives tokens.
    Between starts the operator may remove the key from the environment (D39)."""
    import time

    settings = setup.settings
    if settings.secrets_key is None:
        raise GithubSetupError("the secrets key is needed to keep the GitHub app's key")
    assert cfg.org is not None  # required when enabled
    clock = time.time() if now is None else now
    store = SecretsStore(settings.secrets_key.get_secret_value())
    url = settings.database_url.get_secret_value()
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        try:
            stored = await store.get(conn, SECRET_NAME, kind="api_key")
        except SecretsError:
            log.warning("the GitHub app's key on file doesn't decrypt")
            stored = None
        if cfg.app_id and cfg.app_key:
            given = parse(App(cfg.app_id, cfg.app_key.get_secret_value()).to_json())
            assert given is not None
        elif stored is not None and (on_file := parse(stored)) is not None:
            given = on_file
        else:
            raise GithubSetupError(cfg.unset("app_id", "app_key"))
        app, slug = await _checked(cfg.base_url, given, cfg.org, transport, clock)
        if app.to_json() != stored:
            await store.put(conn, SECRET_NAME, app.to_json(), kind="api_key")
            log.info("stored the GitHub app's key", extra={"app": slug, "org": cfg.org})
        else:
            log.info("GitHub app's key on file works", extra={"app": slug})


@dataclass(frozen=True)
class GithubApps:
    """Each bot's own GitHub App (D40, R19): ``BOT_APPS`` gives its ``app_id`` and
    ``private_key``; its installation on the org is found and its key checked. The repos it may
    reach are the installation's, which the operator picks in GitHub."""

    kind: ClassVar[str] = "api_key"
    transport: httpx.AsyncBaseTransport | None = None
    now: float | None = None

    async def check(
        self, bot: str, given: Mapping[str, str], cfg: HostedSettings
    ) -> tuple[Found, str]:
        import time

        assert isinstance(cfg, GithubSettings) and cfg.org is not None
        if not given.get("app_id") or not given.get("private_key"):
            raise GithubSetupError(f"BOT_APPS for {bot} needs app_id and private_key")
        app = parse(App(given["app_id"], given["private_key"]).to_json())
        assert app is not None
        clock = time.time() if self.now is None else self.now
        found, slug = await _checked(cfg.base_url, app, cfg.org, self.transport, clock)
        return Found(found.app_id, None, True, f"{slug}[bot]"), found.to_json()


CONNECTOR = Connector(
    name="github",
    type="git",
    settings=GithubSettings,
    secret=SECRET_NAME,
    server=build_server,
    ensure=ensure_github,
    auth=("Authorization", "Bearer {}"),
    access="checked",
    risks=RISKS,
    writes_as_bot=True,
    bot_apps=GithubApps(),
    client_auth=lambda credential, base_url: auth_for(credential, base_url),
)
