"""What every connector is made of (D30): its settings, read from ``COWORKERS_<NAME>__*``, and
the ``Connector`` object that ties its type, credential, MCP server and setup together. A chat
connector (R10) also builds the chat interface and says what its bots may be named."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, ClassVar, Self

from psycopg import AsyncConnection
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from coworkers_platform.chat import ChatInterface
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


@dataclass(frozen=True)
class Setup:
    """What a connector's setup needs besides its own settings: the database and secrets key
    from the platform's settings, and the catalog, to know which agents are on."""

    settings: Settings
    catalog: Catalog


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
    # A chat connector's (R10): the chat interface, with the bots' credentials from the secrets
    # store, and the rule its bot names follow, which agents' specs are checked against.
    chat: Callable[[AsyncConnection, SecretsStore, S, Setup], Awaitable[ChatInterface]] | None = (
        None
    )
    bot_rule: BotRule | None = None

    def headers(self, credential: str) -> dict[str, str]:
        """The shared account's auth header, for the platform's own calls (seeding, undo)."""
        name, fmt = self.auth
        return {name: fmt.format(credential)}
