"""The one list of MCP servers in code (M4): each is built in this process (S21) with its
credential from the secrets store (M12), which never travels in a call."""

from __future__ import annotations

import logging
from typing import Any

from coworkers_mcp_bookstack import build_server as build_bookstack
from coworkers_mcp_gitea import build_server as build_gitea
from coworkers_mcp_mattermost import build_server as build_mattermost
from coworkers_mcp_redmine import build_server as build_redmine
from psycopg import AsyncConnection

from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings

log = logging.getLogger(__name__)

REDMINE_SECRET = "redmine.api_key"  # noqa: S105 - the name; the bootstrap writes the value
GITEA_SECRET = "gitea.token"  # noqa: S105 - the name
MATTERMOST_READER_SECRET = "mattermost.reader"  # noqa: S105 - the name
BOOKSTACK_SECRET = "bookstack.token"  # noqa: S105 - the name; the value is <id>:<secret>


async def build_servers(
    conn: AsyncConnection, store: SecretsStore, settings: Settings
) -> dict[str, Any]:
    """Server name → server object, for each server whose system and credential are set up.
    A missing one is left out, so its tools fail the run that names them, with a clear reason."""
    servers: dict[str, Any] = {}
    if settings.redmine_url:
        key = await store.get(conn, REDMINE_SECRET, kind="api_key")
        if key is None:
            log.warning("no Redmine credential in the secrets store; the bootstrap makes it")
        else:
            servers["redmine"] = build_redmine(
                settings.redmine_url, key, public_url=settings.redmine_public_url
            )
    if settings.gitea_url:
        token = await store.get(conn, GITEA_SECRET, kind="api_key")
        if token is None:
            log.warning("no Gitea credential in the secrets store; the bootstrap makes it")
        else:
            servers["gitea"] = build_gitea(
                settings.gitea_url, token, public_url=settings.gitea_public_url
            )
    if settings.bookstack_url:
        token = await store.get(conn, BOOKSTACK_SECRET, kind="api_key")
        if token is None:
            log.warning("no BookStack credential in the secrets store; the bootstrap makes it")
        else:
            servers["bookstack"] = build_bookstack(
                settings.bookstack_url, token, public_url=settings.bookstack_public_url
            )
    if settings.mattermost_url:
        token = await store.get(conn, MATTERMOST_READER_SECRET, kind="api_key")
        if token is None:
            log.warning("no Mattermost reader token in the secrets store; the bootstrap makes it")
        else:
            servers["mattermost"] = build_mattermost(
                settings.mattermost_url, token, public_url=settings.mattermost_public_url
            )
    log.info("MCP servers ready", extra={"servers": sorted(servers)})
    return servers
