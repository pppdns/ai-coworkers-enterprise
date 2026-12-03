"""Linear as MCP tools for platform agents (M4, R19).

Linear can't act as another user, so the server checks the requester's access itself
(``checked``, D42): it reads with the platform's own Linear app, decides from the requester's
teams what they may see, and writes with the agent's bot's own app (D40). The credentials are
given when the server is built and never sent to the model. This package talks to the platform
only through MCP (M40).
"""

from coworkers_mcp_linear.server import RISKS, build_server

__all__ = ["RISKS", "build_server"]
