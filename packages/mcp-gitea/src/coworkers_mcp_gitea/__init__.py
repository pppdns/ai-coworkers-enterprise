"""Gitea as MCP tools for platform agents (M4).

Every call acts as the requester the caller names in the call's MCP metadata (``_meta.act_as``),
through Gitea's ``Sudo`` header, so Gitea applies its own permissions (S4): repo access, branch
protection, required approvals. The credential is an admin token (the shared agent account,
S12), given when the server is built and never sent to the model. This package talks to the
platform only through MCP (M40).
"""

from coworkers_mcp_gitea.server import RISKS, build_server

__all__ = ["RISKS", "build_server"]
