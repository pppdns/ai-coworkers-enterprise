"""Every platform-agent tool call goes through here (M4): the MCP client that carries the
requester to each server, and the repeat check that keeps a finished write from being made
again (M15). The policy check, in ``policy``, runs outside both (M43)."""

from coworkers_platform.tool_gateway.gateway import ToolGateway, ToolGatewayError, audience_of
from coworkers_platform.tool_gateway.repeat import RepeatCheck, result_audience, write_key
from coworkers_platform.tool_gateway.servers import (
    BOOKSTACK_SECRET,
    GITEA_SECRET,
    MATTERMOST_READER_SECRET,
    REDMINE_SECRET,
    build_servers,
)

__all__ = [
    "BOOKSTACK_SECRET",
    "GITEA_SECRET",
    "MATTERMOST_READER_SECRET",
    "REDMINE_SECRET",
    "RepeatCheck",
    "ToolGateway",
    "ToolGatewayError",
    "audience_of",
    "build_servers",
    "result_audience",
    "write_key",
]
