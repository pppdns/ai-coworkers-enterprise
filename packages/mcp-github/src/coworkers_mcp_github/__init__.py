"""GitHub as MCP tools for platform agents (M4, R19).

GitHub can't act as another user, so the server checks the requester's permission itself
(``checked``, D42): it reads as the platform's GitHub App, asks GitHub for the requester's role
on each repo first, and writes with the agent's bot's own app (D40). The credentials are given
when the server is built and never sent to the model. This package talks to the platform only
through MCP (M40).
"""

from coworkers_mcp_github.server import RISKS, build_server

__all__ = ["RISKS", "build_server"]
