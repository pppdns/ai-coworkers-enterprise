"""Redmine as MCP tools for platform agents (M4).

Every call acts as the requester the caller names in the call's MCP metadata (``_meta.act_as``),
through Redmine's ``X-Redmine-Switch-User``, so Redmine applies its own permissions (S4). The
credential is an admin API key (the shared agent account, S12), given when the server is built
and never sent to the model. This package talks to the platform only through MCP (M40).
"""

from coworkers_mcp_redmine.server import RISKS, build_server

__all__ = ["RISKS", "build_server"]
