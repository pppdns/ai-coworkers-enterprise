"""App settings from the environment (``COWORKERS_*``) and from secret files in mounted volumes.

Secret files are written by the stack, never by a person (docs/decisions/tracing-ui.md):
- ``COWORKERS_SECRETS_DIR`` (volume ``platform-secrets``): ``phoenix_api_key``, ``redaction_key``,
  ``secrets_key`` (the secrets store's, M12).
- ``COWORKERS_PHOENIX_SECRETS_DIR`` (volume ``phoenix-secrets``): ``admin_secret``. Mounted only into
  the bootstrap, which uses it to create the app's Phoenix API key.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _read(directory: Path | None, name: str) -> SecretStr | None:
    if directory is None:
        return None
    path = directory / name
    if not path.is_file():
        return None
    value = path.read_text().strip()
    return SecretStr(value) if value else None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="COWORKERS_", extra="ignore", frozen=False)

    database_url: SecretStr
    log_level: str = "INFO"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    phoenix_url: str | None = None
    phoenix_project: str = "coworkers-platform"
    secrets_dir: Path | None = None
    phoenix_secrets_dir: Path | None = None
    worker_heartbeat_file: Path = Path("/tmp/coworkers-platform-worker.heartbeat")  # noqa: S108
    worker_heartbeat_seconds: float = 10.0

    # Redmine (M4, S4): where the worker's MCP server reaches it, and where people do, for links.
    redmine_url: str | None = None
    redmine_public_url: str | None = None
    # Gitea and BookStack (MS4): the same pair each.
    gitea_url: str | None = None
    gitea_public_url: str | None = None
    bookstack_url: str | None = None
    bookstack_public_url: str | None = None
    # Mattermost (MS3): where the app reaches it, where people do (for links), the URL Mattermost
    # calls when someone clicks an approval button, and the team bots join (H3).
    mattermost_url: str | None = None
    mattermost_public_url: str | None = None
    mattermost_actions_url: str | None = None
    mattermost_team: str = "foo"
    # Platform admins (M13): logins that may read any run's data; each view is audit-logged.
    # Comma-separated in the environment: COWORKERS_PLATFORM_ADMINS=admin,ops.lead
    platform_admins: Annotated[list[str], NoDecode] = []

    # The built-in agents, policies and team file (M41). The image copies agents/ to /app.
    config_dir: Path = Path("agents")
    # The scenario seed's data (D19), which the bootstrap writes; the image copies it to /app.
    scenario_dir: Path | None = None
    # The model list (M28): a spec names an entry, never a provider. IDs are Anthropic's; the
    # gateway turns them into each route's own.
    models: dict[str, str] = {
        "default": "claude-opus-5-5",
        "balanced": "claude-sonnet-5-5",
        "fast": "claude-haiku-5-5",
    }
    # The queue (M18, M14): jobs one worker runs at once; a lease renewed every third of
    # its length; attempts before a run fails; how often to look without a NOTIFY.
    worker_concurrency: int = 4
    job_lease_seconds: float = 30.0
    job_max_attempts: int = 3
    job_poll_seconds: float = 5.0
    # The upstream route (D20): Vercel AI Gateway, or Anthropic directly (the per-machine switch).
    llm_route: Literal["vercel", "anthropic"] = "vercel"
    # Run limits (M17): the platform's defaults, which a spec can only lower.
    run_max_steps: int = 30
    run_max_tokens: int = 400_000
    run_max_cost_usd: float = 5.0
    run_max_seconds: float = 600.0

    # Filled from the secret files; the environment is only a fallback (tests, local runs),
    # so a key the bootstrap replaces in the volume always wins.
    phoenix_api_key: SecretStr | None = None
    phoenix_admin_secret: SecretStr | None = None
    redaction_key: SecretStr | None = None
    secrets_key: SecretStr | None = None
    # The UI password of Phoenix's built-in admin; only the bootstrap gets it.
    phoenix_admin_password: SecretStr | None = None
    # The seed's Redmine admin password; only the bootstrap gets it, to create the shared agent
    # account (S12) and its API key, which goes to the secrets store (M12).
    redmine_admin_password: SecretStr | None = None
    # The seed's Mattermost admin password; only the bootstrap gets it, to create the agents'
    # bots (H3) and their tokens, which go to the secrets store (M12).
    mattermost_admin_password: SecretStr | None = None
    # The seed's Gitea and BookStack admin passwords; only the bootstrap gets them, for their
    # shared agent accounts (S12) and tokens, which go to the secrets store (M12).
    gitea_admin_password: SecretStr | None = None
    bookstack_admin_password: SecretStr | None = None
    # The platform's LLM key for its route (S20), from the root .env through Compose.
    ai_gateway_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None

    @field_validator("platform_admins", mode="before")
    @classmethod
    def _comma_list(cls, value: object) -> object:
        if isinstance(value, str):
            return [login.strip() for login in value.split(",") if login.strip()]
        return value

    @field_validator("ai_gateway_api_key", "anthropic_api_key", mode="before")
    @classmethod
    def _empty_is_unset(cls, value: object) -> object:
        # Compose passes an unset key as "": that means no key, not an empty one.
        return None if value == "" else value

    @model_validator(mode="after")
    def _load_secret_files(self) -> Self:
        self.phoenix_api_key = _read(self.secrets_dir, "phoenix_api_key") or self.phoenix_api_key
        self.redaction_key = _read(self.secrets_dir, "redaction_key") or self.redaction_key
        self.secrets_key = _read(self.secrets_dir, "secrets_key") or self.secrets_key
        self.phoenix_admin_secret = (
            _read(self.phoenix_secrets_dir, "admin_secret") or self.phoenix_admin_secret
        )
        return self

    def llm_api_key(self) -> str | None:
        key = self.ai_gateway_api_key if self.llm_route == "vercel" else self.anthropic_api_key
        return key.get_secret_value() if key is not None else None

    def secret_values(self) -> list[tuple[str, str]]:
        """``(value, kind)`` for every secret loaded, for the redactor (D13)."""
        out: list[tuple[str, str]] = []
        url = self.database_url.get_secret_value()
        out.append((url, "connection_string"))
        if password := urlsplit(url).password:
            out.append((password, "password"))
        for value, kind in (
            (self.phoenix_api_key, "api_key"),
            (self.phoenix_admin_secret, "secret"),
            (self.redaction_key, "secret"),
            (self.secrets_key, "secret"),
            (self.phoenix_admin_password, "password"),
            (self.redmine_admin_password, "password"),
            (self.mattermost_admin_password, "password"),
            (self.gitea_admin_password, "password"),
            (self.bookstack_admin_password, "password"),
            (self.ai_gateway_api_key, "api_key"),
            (self.anthropic_api_key, "api_key"),
        ):
            if value is not None:
                out.append((value.get_secret_value(), kind))
        return out


def load_settings() -> Settings:
    return Settings()  # required fields come from the environment


__all__ = ["Settings", "load_settings"]
