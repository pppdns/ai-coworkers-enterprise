"""What every connector is made of (D30): its settings, read from ``COWORKERS_<NAME>__*``, and
the ``Connector`` object that ties its type, credential, MCP server and setup together. A chat
connector (R10) also builds the chat interface and says what its bots may be named. Each says how
it acts for a person, and how a person's account there is found (D38)."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, ClassVar, Literal, Protocol, Self, runtime_checkable

import httpx
from psycopg import AsyncConnection
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from coworkers_platform.chat import ChatInterface, SignIn
from coworkers_platform.identity import Accounts, Directory
from coworkers_platform.management import BotRule, Catalog, ConnectorType
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings


class ConnectorSetupError(Exception):
    """A connector's setup failed; the bootstrap logs it and goes on without the connector."""


class ConnectorSettings(BaseSettings):
    """One connector's settings. Each connector's subclass sets the prefix
    ``COWORKERS_<NAME>__``; a connector is on only with ``ENABLED=true``, and an enabled one
    must have every field in ``REQUIRED``."""

    # An empty variable means unset, so `ENABLED=` is off and an empty `URL=` is missing.
    model_config = SettingsConfigDict(extra="ignore", frozen=True, env_ignore_empty=True)
    REQUIRED: ClassVar[tuple[str, ...]] = ("url",)
    # Whether the tool knows an account by its email (BookStack, Wiki.js) rather than a login.
    ACCOUNTS_BY_EMAIL: ClassVar[bool] = False

    enabled: bool = False
    url: str | None = None  # where the platform reaches it
    public_url: str | None = None  # where people do, for links
    # The tool's admin, whom only the bootstrap signs in as, to set up the shared account (M41).
    admin_login: str | None = None  # BookStack signs in by email, so there it's the email
    admin_password: SecretStr | None = None
    # The shared account the platform's calls come through (S12), in every tool.
    account_login: str = "coworkers"
    account_name: str = "Coworkers"
    account_email: str | None = None  # needed where the tool keys or creates accounts by email
    # A person's account here (D38): found by their chat account's email, or the same login
    # (`login`). `ACCOUNTS` maps a chat login to the account here, for anyone neither finds,
    # as JSON: `{"sam.lee": "slee"}`. A chat connector's accounts are the logins.
    match_by: Literal["email", "login"] = "email"
    accounts: dict[str, str] = {}
    # Each bot's own account here and the tool's groups it's in (D40), as JSON:
    # `{"standup-it": ["it"]}`. A run nobody asked for, such as a scheduled one, acts as it; the
    # bootstrap makes the account and keeps its groups to this list. A bot not named has none.
    bot_groups: dict[str, list[str]] = {}

    @model_validator(mode="after")
    def _required_when_enabled(self) -> Self:
        if self.enabled:
            missing = [self.env(f) for f in self.REQUIRED if not getattr(self, f)]
            if missing:
                raise ValueError(f"enabled, but {', '.join(missing)} isn't set")
        return self

    def env(self, field: str) -> str:
        """The variable that sets ``field``, for messages."""
        return f"{self.model_config.get('env_prefix', '')}{field.upper()}"

    def bot_login(self, bot: str) -> str:
        """The login of ``bot``'s account here: its name, unless ``ACCOUNTS`` names another."""
        return self.accounts.get(bot, bot)

    def bot_email(self, bot: str) -> str | None:
        """The email ``bot``'s account gets: its login at the shared account's domain."""
        login = self.bot_login(bot)
        if "@" in login:
            return login
        if not self.account_email or "@" not in self.account_email:
            return None
        return f"{login}@{self.account_email.rsplit('@', 1)[1]}"

    def bot_account(self, bot: str) -> str | None:
        """``bot``'s account as the MCP server knows it (D40), or None for a bot
        ``BOT_GROUPS`` doesn't name."""
        if bot not in self.bot_groups:
            return None
        return self.bot_email(bot) if self.ACCOUNTS_BY_EMAIL else self.bot_login(bot)

    def admin(self) -> tuple[str, str] | None:
        """The admin's login and password, or None unless both are set."""
        if self.admin_login and self.admin_password:
            return self.admin_login, self.admin_password.get_secret_value()
        return None

    def unset(self, *fields: str) -> str:
        """A message naming the variables to set, for a step that needs ``fields``."""
        return " and ".join(self.env(f) for f in fields) + " must be set for the setup"

    def server_options(self) -> dict[str, Any]:
        """Extra keyword arguments for the connector's ``build_server``."""
        return {}

    @property
    def base_url(self) -> str:
        assert self.url is not None  # checked when enabled
        return self.url


class HostedSettings(ConnectorSettings):
    """A hosted tool's settings (R19): its URLs default to the vendor's, and its bots are apps
    the operator makes and installs there (D40), each with the credential it signs in with.
    ``BOT_APPS`` is JSON, bot → that app's credential fields as an object; only the bootstrap
    reads it (D39), and keeps each in the secrets store."""

    bot_apps: SecretStr | None = None

    @model_validator(mode="after")
    def _bot_apps_parse(self) -> Self:
        self.apps()
        return self

    def apps(self) -> dict[str, dict[str, str]]:
        """Bot → its app's credential fields, from ``BOT_APPS``; a malformed value is an error
        at load, naming the setting but never its content."""
        if self.bot_apps is None:
            return {}
        try:
            raw = json.loads(self.bot_apps.get_secret_value())
        except ValueError:
            raw = None
        ok = isinstance(raw, dict) and all(
            isinstance(fields, dict) and all(isinstance(v, str | int) for v in fields.values())
            for fields in raw.values()
        )
        if not ok:
            raise ValueError(
                f"{self.env('bot_apps')} must be a JSON object: bot → its app's fields"
            )
        return {bot: {k: str(v) for k, v in fields.items()} for bot, fields in raw.items()}


@dataclass(frozen=True)
class Setup:
    """What a connector's setup needs besides its own settings: the database and secrets key
    from the platform's settings, and the catalog, to know which agents are on."""

    settings: Settings
    catalog: Catalog


# How a connector's tool applies a person's own permissions (S4, M11): the tool itself, called
# as them (`as_user`: Redmine's switch-user, Gitea's `Sudo`), or the MCP server, which checks
# their permissions before it reads or writes as the shared account (`checked`).
Access = Literal["as_user", "checked"]

# A lookup through the connector's tool as the shared account (its credential and base URL set
# on the client): a person's account there by their email, or a login's email.
Lookup = Callable[[httpx.AsyncClient, str], Awaitable[str | None]]


# A bot's own account in a tool, kept by the bootstrap (D40, ``connectors.bots``).
@dataclass(frozen=True)
class Found:
    """An account in the tool: its id there, which the platform records for the bots it made
    and a login reused later doesn't share; its email; whether it may sign in; and its login,
    where the tool's API names users by it (Gitea)."""

    id: str
    email: str | None
    active: bool
    login: str = ""


class BotTool(Protocol):
    """What the sync needs from one tool, as its shared account."""

    async def find(self, login: str, email: str) -> Found | None:
        """The account with this login (or, where the tool keys accounts by email, email)."""
        ...

    async def create(self, login: str, email: str, name: str, groups: set[str]) -> Found:
        """A new, non-admin account in ``groups``."""
        ...

    async def groups(self, account: Found) -> set[str]:
        """The names of the groups it's in."""
        ...

    async def set_groups(self, account: Found, groups: set[str]) -> None:
        """Put it in exactly ``groups``; a name the tool doesn't have is a setup error."""
        ...

    async def set_active(self, account: Found, active: bool) -> None:
        """Let it sign in, or not."""
        ...


@runtime_checkable
class BotWriter(Protocol):
    """A tool that can't act as another user (``access="checked"``), whose server writes as each
    bot's own account instead (D40, R15c): the bootstrap keeps a credential per bot for it."""

    kind: ClassVar[str]  # the credential's kind, for the redactor: ``api_key``, ``password``

    async def credential(self, account: Found, have: str | None, cfg: ConnectorSettings) -> str:
        """A credential ``account`` writes with: ``have`` while it works, else a new one. A
        ``ConnectorSetupError`` when the tool won't give it one, such as no API access."""
        ...


class BotApps(Protocol):
    """A hosted tool whose bots are apps the operator made and installed (D40, R19): the
    bootstrap checks each app's credential and records the app, but grants it nothing; the
    tool's own settings say what each app reaches."""

    kind: ClassVar[str]  # the stored credential's kind, for the redactor

    async def check(
        self, bot: str, given: Mapping[str, str], cfg: HostedSettings
    ) -> tuple[Found, str]:
        """The app's actor in the tool and the credential to store for it (from ``given``,
        ``BOT_APPS``'s fields), or a ``ConnectorSetupError`` when the tool refuses it."""
        ...


@dataclass(frozen=True)
class Connector[S: ConnectorSettings]:
    """One company tool the platform works with (D30). Its MCP server is built in process with
    the credential its setup stored under ``secret`` (S21, M12)."""

    name: str
    type: ConnectorType
    settings: type[S]
    secret: str  # the name of its credential in the secrets store
    server: Callable[..., Any]  # the MCP package's build_server(url, token, public_url=...)
    ensure: Callable[[Setup, S], Awaitable[None]]  # its part of the bootstrap (M41)
    auth: tuple[str, str]  # the header that carries the credential, and its value's format
    access: Access
    # Every tool its MCP server has, with its risk class (M10): the package's RISKS. Specs,
    # policy tests and type-neutral eval expectations are checked against it.
    risks: Mapping[str, str]
    # The account a person has here, found by email: exactly one, else None (D38). A chat
    # connector has none: the person's login there is their account.
    find_account: Lookup | None = None
    # A chat connector's (R10): the chat interface, with the bots' credentials from the secrets
    # store, and the rule its bot names follow, which agents' specs are checked against.
    chat: Callable[[AsyncConnection, SecretsStore, S, Setup], Awaitable[ChatInterface]] | None = (
        None
    )
    bot_rule: BotRule | None = None
    # A chat connector's sign-in for the web console (R16), with the OAuth app its setup made.
    sign_in: Callable[[AsyncConnection, SecretsStore, S], Awaitable[SignIn | None]] | None = None
    email_of: Lookup | None = None  # a chat connector's: a login's email, to find it elsewhere
    # One that can be the directory (D33): people's teams, read as the shared account, with
    # each person's account there found as runs find it.
    directory: Callable[[httpx.AsyncClient, Accounts], Directory] | None = None
    # One whose bots can have accounts of their own there (D40): the tool's side of keeping
    # them, as the shared account. Without it, ``BOT_GROUPS`` can't be set.
    bots: Callable[[httpx.AsyncClient], BotTool] | None = None
    # One whose server writes as the agent's bot (its ``bots`` part is a ``BotWriter``, R15c): it
    # gets each bot's account and credential, and refuses a write for a bot with none.
    writes_as_bot: bool = False
    # A hosted tool's (R19): its bots are apps, which the bootstrap checks and records rather
    # than makes. Without it or ``bots``, a bot has no account there.
    bot_apps: BotApps | None = None
    # One whose stored credential isn't a header value but what tokens are got with (an app's
    # key): the httpx auth that gets, keeps and renews them from the tool at the base URL, for
    # the platform's own calls.
    client_auth: Callable[[str, str], httpx.Auth] | None = None

    def headers(self, credential: str) -> dict[str, str]:
        """The shared account's auth header, for the platform's own calls (lookups, undo)."""
        name, fmt = self.auth
        return {name: fmt.format(credential)}

    def client(self, base_url: str, credential: str, *, timeout: float) -> httpx.AsyncClient:
        """A client for the platform's own calls to the tool, as the shared account."""
        if self.client_auth is not None:
            return httpx.AsyncClient(
                base_url=base_url, auth=self.client_auth(credential, base_url), timeout=timeout
            )
        return httpx.AsyncClient(
            base_url=base_url, headers=self.headers(credential), timeout=timeout
        )
