"""Wiki.js as MCP tools for platform agents (M4).

Wiki.js's API keys act as its first admin, so the server checks the requester's own rights
before it reads or writes (``checked``, as BookStack's): their groups' permissions and page
rules, under Wiki.js's own precedence (``access``). The requester is the Wiki.js user whose
email the caller names in its MCP metadata (``_meta.act_as``). The credential is the shared API
key (S12), given when the server is built and never sent to the model. This package talks to
the platform only through MCP (M40).
"""

from coworkers_mcp_wikijs.server import RISKS, build_server

__all__ = ["RISKS", "build_server"]
