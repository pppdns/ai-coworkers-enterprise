"""The Mattermost connector (D30, type ``chat``): its settings, its MCP server (reads, as the
requester), the chat interface on Mattermost (``adapter``, intake through ``websocket``), and its
part of the bootstrap (``setup``): each agent's bot and its token. Only this package and the
registry's list know Mattermost (R10)."""

from coworkers_mcp_mattermost import build_server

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
    MATTERMOST_READER_SECRET,
    MattermostSetupError,
    ensure_mattermost_bots,
)

CONNECTOR = Connector(
    name="mattermost",
    type="chat",
    settings=MattermostSettings,
    secret=MATTERMOST_READER_SECRET,
    server=build_server,
    ensure=ensure_mattermost_bots,
    auth=("Authorization", "Bearer {}"),
    chat=load_mattermost,
    bot_rule=BOT_RULE,
)

__all__ = [
    "ACTIONS_KEY_SECRET",
    "BOT_RULE",
    "CONNECTOR",
    "MATTERMOST_READER_SECRET",
    "MattermostChat",
    "MattermostSettings",
    "MattermostSetupError",
    "bot_secret",
    "ensure_mattermost_bots",
    "load_mattermost",
    "with_source_note",
]
