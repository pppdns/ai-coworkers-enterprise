"""The Mattermost connector (D30, type ``chat``): its settings, its MCP server (reads, as the
requester), the chat interface on Mattermost (``adapter``, intake through ``websocket``), and its
part of the bootstrap (``setup``): each agent's bot and its token, and the web console's OAuth
app (R16), which people sign in to the console through (``signin``). Only this package and the
registry's list know Mattermost (R10). A person's Mattermost username is their login on the
platform, and their Mattermost email finds their accounts in the other tools (D38)."""

import httpx
from coworkers_mcp_mattermost import RISKS, build_server

from coworkers_platform.connectors.base import Connector
from coworkers_platform.connectors.mattermost.adapter import (
    ACTIONS_KEY_SECRET,
    MattermostChat,
    bot_secret,
    load_mattermost,
    with_source_note,
)
from coworkers_platform.connectors.mattermost.config import BOT_RULE, MattermostSettings
from coworkers_platform.connectors.mattermost.setup import (
    CONSOLE_APP,
    MATTERMOST_READER_SECRET,
    MattermostSetupError,
    ensure_console_app,
    ensure_mattermost_bots,
)
from coworkers_platform.connectors.mattermost.signin import MattermostSignIn, load_sign_in


async def email_of(client: httpx.AsyncClient, login: str) -> str | None:
    """The email of the Mattermost user ``login``, as the reader bot, a system admin, sees it."""
    resp = await client.get(f"/api/v4/users/username/{login}")
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return resp.json().get("email") or None


CONNECTOR = Connector(
    name="mattermost",
    type="chat",
    settings=MattermostSettings,
    secret=MATTERMOST_READER_SECRET,
    server=build_server,
    ensure=ensure_mattermost_bots,
    auth=("Authorization", "Bearer {}"),
    access="checked",
    risks=RISKS,
    chat=load_mattermost,
    sign_in=load_sign_in,
    bot_rule=BOT_RULE,
    email_of=email_of,
)

__all__ = [
    "ACTIONS_KEY_SECRET",
    "BOT_RULE",
    "CONNECTOR",
    "CONSOLE_APP",
    "MATTERMOST_READER_SECRET",
    "MattermostChat",
    "MattermostSettings",
    "MattermostSetupError",
    "MattermostSignIn",
    "bot_secret",
    "ensure_console_app",
    "ensure_mattermost_bots",
    "load_mattermost",
    "load_sign_in",
    "with_source_note",
]
