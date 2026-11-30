"""Mattermost reads as MCP tools for platform agents (M4). Only reads: the chat adapter
posts everything a run says (AQ11).

Every call reads with the permissions of the requester named in the call's MCP metadata
(``_meta.act_as``): a search runs as them, with a short-lived access token made for that call
and revoked after it; other reads check their channel membership first (M11). The credential
is the shared agent account's token, a system admin, given when the server is built and never
sent to the model. This package talks to the platform only through MCP (M40).
"""

from coworkers_mcp_mattermost.server import RISKS, build_server

__all__ = ["RISKS", "build_server"]
