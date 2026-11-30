"""Every platform-agent tool call goes through here (M4): the MCP client that carries the
requester to each server, and the repeat check that keeps a finished write from being made
again (M15). The policy check, in ``policy``, runs outside both (M43). The servers themselves
come from the connectors (``connectors.build_servers``)."""

from coworkers_platform.tool_gateway.gateway import ToolGateway, ToolGatewayError, audience_of
from coworkers_platform.tool_gateway.repeat import RepeatCheck, write_key

__all__ = [
    "RepeatCheck",
    "ToolGateway",
    "ToolGatewayError",
    "audience_of",
    "write_key",
]
