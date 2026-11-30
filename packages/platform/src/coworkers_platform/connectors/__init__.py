"""The connector registry (D30, R4): every company tool the platform works with, in one list.

A deployment turns a connector on with ``COWORKERS_<NAME>__ENABLED=true`` and its settings
(``COWORKERS_<NAME>__URL`` and so on). Agents resolve against the enabled ones
(``management.Catalog``, D32). Adding a connector means a module here with its settings,
credential name, MCP server and setup, and one line in ``CONNECTORS``; no plugin discovery (M3).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from typing import Any

import httpx
from psycopg import AsyncConnection
from pydantic import SecretStr, ValidationError

from coworkers_platform.connectors import bookstack, gitea, mattermost, redmine
from coworkers_platform.connectors.base import (
    Connector,
    ConnectorSettings,
    ConnectorSetupError,
    Setup,
)
from coworkers_platform.connectors.mattermost import MattermostSettings, load_mattermost
from coworkers_platform.management import Catalog
from coworkers_platform.secrets import SecretsStore

log = logging.getLogger(__name__)

CONNECTORS: tuple[Connector[Any], ...] = (
    redmine.CONNECTOR,
    gitea.CONNECTOR,
    bookstack.CONNECTOR,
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
    if errors:
        raise ConnectorConfigError("; ".join(errors))
    return out


def catalog(enabled: Iterable[str]) -> Catalog:
    """Every connector's type, and which of them are enabled, for loading specs."""
    on = frozenset(enabled)
    if unknown := on - BY_NAME.keys():
        raise ConnectorConfigError(f"no such connector: {', '.join(sorted(unknown))}")
    return Catalog(types={c.name: c.type for c in CONNECTORS}, enabled=on)


def secret_values(enabled: Enabled) -> list[tuple[str, str]]:
    """``(value, kind)`` for every secret setting of each enabled connector, for the redactor
    (D13): any ``SecretStr`` field, so a connector's new secret is covered too."""
    out: list[tuple[str, str]] = []
    for cfg in enabled.values():
        for name in type(cfg).model_fields:
            value = getattr(cfg, name)
            if isinstance(value, SecretStr):
                out.append(
                    (value.get_secret_value(), "password" if "password" in name else "secret")
                )
    return out


async def build_servers(
    conn: AsyncConnection, store: SecretsStore, enabled: Enabled
) -> dict[str, Any]:
    """Connector name → its MCP server, built in this process (S21) with its credential from
    the secrets store (M12), which never travels in a call. One without a credential yet is
    left out, so its tools fail the run that names them, with a clear reason."""
    servers: dict[str, Any] = {}
    for c in CONNECTORS:
        cfg = enabled.get(c.name)
        if cfg is None:
            continue
        token = await store.get(conn, c.secret, kind="api_key")
        if token is None:
            log.warning(
                "no credential in the secrets store; the bootstrap makes it",
                extra={"connector": c.name},
            )
            continue
        servers[c.name] = c.server(cfg.base_url, token, public_url=cfg.public_url)
    log.info("MCP servers ready", extra={"servers": sorted(servers)})
    return servers


async def ensure_all(setup: Setup, enabled: Enabled) -> list[str]:
    """Each enabled connector's setup, in list order; returns the ones that failed. A failure
    is logged and the others go on: the platform starts without that connector's tools, and
    runs that need them fail with a clear reason until the next start fixes it."""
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
    "MattermostSettings",
    "Setup",
    "build_servers",
    "catalog",
    "ensure_all",
    "load",
    "load_mattermost",
    "secret_values",
]
