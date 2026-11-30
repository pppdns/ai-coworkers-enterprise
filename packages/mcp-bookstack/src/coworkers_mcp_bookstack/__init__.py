"""BookStack as MCP tools for platform agents (M4).

BookStack's API can't act as another user, so every call checks the permissions of the
requester named in the call's MCP metadata (``_meta.act_as``) with BookStack's own content
permissions and roles (M11), and writes go through the shared agent account, naming the
requester (S12). This package talks to the platform only through MCP (M40).
"""

from coworkers_mcp_bookstack.server import RISKS, build_server

__all__ = ["RISKS", "build_server"]
