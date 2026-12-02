"""The connector registry (D30, R4): every company tool the platform works with, in one list.

A deployment turns a connector on with ``COWORKERS_<NAME>__ENABLED=true`` and its settings
(``COWORKERS_<NAME>__URL`` and so on). Agents resolve against the enabled ones
(``management.Catalog``, D32). Adding a connector means a module here with its settings,
credential name, MCP server and setup, and one line in ``CONNECTORS``; no plugin discovery (M3).

A chat connector (R10) also builds the chat interface the api hears people through and runs
answer through (``load_chat``). At most one is enabled.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import httpx
from psycopg import AsyncConnection
from pydantic import SecretStr, ValidationError

from coworkers_platform.chat import ChatInterface
from coworkers_platform.connectors import bookstack, gitea, mattermost, redmine, wikijs
from coworkers_platform.connectors.accounts import ToolAccounts
from coworkers_platform.connectors.base import (
    Connector,
    ConnectorSettings,
    ConnectorSetupError,
    Setup,
)
from coworkers_platform.identity import Accounts, Directory, DirectoryError, TeamFileDirectory
from coworkers_platform.management import Catalog
from coworkers_platform.secrets import SecretsStore

log = logging.getLogger(__name__)

CONNECTORS: tuple[Connector[Any], ...] = (
    redmine.CONNECTOR,
    gitea.CONNECTOR,
    bookstack.CONNECTOR,
    wikijs.CONNECTOR,
    mattermost.CONNECTOR,
)
BY_NAME: Mapping[str, Connector[Any]] = {c.name: c for c in CONNECTORS}

# The enabled connectors' settings, by name.
Enabled = Mapping[str, ConnectorSettings]


class ConnectorConfigError(Exception):
    pass


def load() -> dict[str, ConnectorSettings]:
    """Each enabled connector's settings, from the environment. An enabled connector without
    its required settings is an error, so a half-configured tool fails the start loudly."""
    out: dict[str, ConnectorSettings] = {}
    errors: list[str] = []
    for c in CONNECTORS:
        try:
            cfg = c.settings()
        except ValidationError as e:
            prefix = c.settings.model_config.get("env_prefix", "")
            for err in e.errors():
                field = "".join(str(part) for part in err["loc"][:1]).upper()
                errors.append(f"{prefix}{field}: {err['msg']}" if field else err["msg"])
            continue
        if cfg.enabled:
            out[c.name] = cfg
    chats = [name for name in out if BY_NAME[name].type == "chat"]
    if len(chats) > 1:
        errors.append(f"enable one chat connector at most, not {' and '.join(chats)}")
    if errors:
        raise ConnectorConfigError("; ".join(errors))
    return out


def chat_connector(enabled: Iterable[str]) -> Connector[Any] | None:
    """The enabled chat connector, if one is on (``load`` allows one at most)."""
    found = [BY_NAME[name] for name in enabled if BY_NAME[name].type == "chat"]
    if len(found) > 1:
        raise ConnectorConfigError(f"more than one chat connector: {[c.name for c in found]}")
    return found[0] if found else None


def catalog(enabled: Iterable[str]) -> Catalog:
    """Every connector's type, which of them are enabled, and the enabled chat connector's rule
    for bot names, for loading specs."""
    on = frozenset(enabled)
    if unknown := on - BY_NAME.keys():
        raise ConnectorConfigError(f"no such connector: {', '.join(sorted(unknown))}")
    chat = chat_connector(on)
    return Catalog(
        types={c.name: c.type for c in CONNECTORS},
        enabled=on,
        bot_rule=chat.bot_rule if chat else None,
    )


def secret_values() -> list[tuple[str, str]]:
    """``(value, kind)`` for every secret setting of every connector, enabled or not, for the
    redactor (D13): any ``SecretStr`` field, so a connector's new secret is covered too. A
    disabled connector's password can still sit in the environment."""
    out: list[tuple[str, str]] = []
    for c in CONNECTORS:
        try:
            cfg = c.settings()
        except ValidationError:
            continue  # `load` reports it
        for name in type(cfg).model_fields:
            value = getattr(cfg, name)
            if isinstance(value, SecretStr):
                out.append(
                    (value.get_secret_value(), "password" if "password" in name else "secret")
                )
    return out


async def ready(conn: AsyncConnection, store: SecretsStore, enabled: Enabled) -> dict[str, str]:
    """Each enabled connector whose credential is in the secrets store, with that credential.
    The api and the worker resolve agents against ``catalog(ready)``, so they agree: a connector
    whose setup failed or hasn't run counts as off, and an agent that needs it is off with a
    reason while one that only uses it optionally runs without it."""
    out: dict[str, str] = {}
    for c in CONNECTORS:
        if c.name not in enabled:
            continue
        token = await store.get(conn, c.secret, kind="api_key")
        if token is None:
            log.warning(
                "no credential in the secrets store; the bootstrap makes it",
                extra={"connector": c.name},
            )
            continue
        out[c.name] = token
    return out


def build_servers(enabled: Enabled, credentials: Mapping[str, str]) -> dict[str, Any]:
    """Connector name → its MCP server, built in this process (S21) with its credential from
    the secrets store (M12), which never travels in a call. ``credentials`` are ``ready``'s:
    one without a credential yet is left out."""
    servers: dict[str, Any] = {}
    for name, token in credentials.items():
        c, cfg = BY_NAME[name], enabled[name]
        servers[c.name] = c.server(
            cfg.base_url, token, public_url=cfg.public_url, **cfg.server_options()
        )
    log.info("MCP servers ready", extra={"servers": sorted(servers)})
    return servers


def accounts(enabled: Enabled, credentials: Mapping[str, str]) -> ToolAccounts:
    """People's accounts in the enabled tools (D38), looked up as the shared account with the
    credentials ``ready`` found."""
    clients = {
        name: httpx.AsyncClient(
            base_url=enabled[name].base_url, headers=BY_NAME[name].headers(token), timeout=20
        )
        for name, token in credentials.items()
        if name in enabled
    }
    return ToolAccounts(BY_NAME, enabled, clients)


def check_directory(name: str | None, enabled: Enabled) -> None:
    """That the connector named as the directory (D33) can be one and is enabled, so a wrong
    ``COWORKERS_DIRECTORY`` stops the start rather than leave everyone outside every team."""
    if name is None:
        return
    c = BY_NAME.get(name)
    if c is None or c.directory is None:
        can = sorted(n for n, c in BY_NAME.items() if c.directory is not None)
        raise ConnectorConfigError(
            f"COWORKERS_DIRECTORY: {name} can't be the directory (these can: {', '.join(can)})"
        )
    if name not in enabled:
        raise ConnectorConfigError(f"COWORKERS_DIRECTORY: {name} isn't enabled")


class _NotReady:
    """The directory connector before its setup stored its credential: nobody's teams."""

    def __init__(self, name: str) -> None:
        self._name = name

    async def teams_of(self, login: str) -> frozenset[str]:
        raise DirectoryError(f"{self._name} has no credential yet")

    async def aclose(self) -> None:
        pass


def directory(
    name: str | None,
    enabled: Enabled,
    credentials: Mapping[str, str],
    accounts: Accounts,
    team_file: Path | None = None,
) -> Directory:
    """People's teams (D33): the directory connector's view, read as its shared account, or the
    team file when no connector is named (with no file, nobody is in a team)."""
    check_directory(name, enabled)
    if name is None:
        if team_file is None:
            log.warning("no directory connector or team file: nobody is in a team (D33)")
        return TeamFileDirectory(team_file)
    c = BY_NAME[name]
    assert c.directory is not None  # checked
    if name not in credentials:
        return _NotReady(name)
    client = httpx.AsyncClient(
        base_url=enabled[name].base_url, headers=c.headers(credentials[name]), timeout=20
    )
    return c.directory(client, accounts)


async def load_chat(
    conn: AsyncConnection, store: SecretsStore, enabled: Enabled, setup: Setup
) -> ChatInterface | None:
    """The enabled chat connector's chat interface, with its bots' credentials from the secrets
    store, or ``None`` when no chat connector is on."""
    c = chat_connector(enabled)
    if c is None or c.chat is None:
        return None
    return await c.chat(conn, store, enabled[c.name], setup)


async def ensure_all(setup: Setup, enabled: Enabled) -> list[str]:
    """Each enabled connector's setup, in list order; returns the ones that failed. A failure
    is logged and the others go on: with no credential stored, the worker treats that
    connector as off (``build_servers``) until the next start fixes it."""
    failed: list[str] = []
    for c in CONNECTORS:
        cfg = enabled.get(c.name)
        if cfg is None:
            log.info("connector off; skipping its setup", extra={"connector": c.name})
            continue
        try:
            await c.ensure(setup, cfg)
        except ConnectorSetupError, httpx.HTTPError:
            log.exception("couldn't set up a connector", extra={"connector": c.name})
            failed.append(c.name)
    return failed


__all__ = [
    "BY_NAME",
    "CONNECTORS",
    "Connector",
    "ConnectorConfigError",
    "ConnectorSettings",
    "ConnectorSetupError",
    "Enabled",
    "Setup",
    "ToolAccounts",
    "accounts",
    "build_servers",
    "catalog",
    "chat_connector",
    "check_directory",
    "directory",
    "ensure_all",
    "load",
    "load_chat",
    "ready",
    "secret_values",
]
