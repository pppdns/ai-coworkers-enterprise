"""Builds an agent's toolsets from its spec's ``tools`` list, one MCP server per system (M4).

The platform's servers run in the worker process (S21) and get the requester and the run in
each call's MCP metadata, set here and never by the model.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.toolsets import AbstractToolset

from coworkers_platform.identity import Principal


class ToolGatewayError(Exception):
    pass


def audience_of(result: Any) -> str:
    """Who may read a tool result (M23): ``public`` only if its server marked every part so.
    Our servers mark each object with ``audience``; anything unmarked counts as restricted."""
    if isinstance(result, dict):
        return "public" if result.get("audience") == "public" else "restricted"
    if isinstance(result, list):
        return "public" if all(audience_of(item) == "public" for item in result) else "restricted"
    return "restricted"


def model_name(spec_name: str) -> str:
    """``redmine.search_issues`` → ``redmine_search_issues``: providers allow no dots."""
    server, tool = spec_name.split(".", 1)
    return f"{server}_{tool}"


class ToolGateway:
    def __init__(self, servers: Mapping[str, Any]) -> None:
        """``servers`` maps a server name to what MCPToolset connects to (an in-process
        FastMCP server object, S21)."""
        self._servers = dict(servers)

    def toolsets(
        self,
        tools: list[str],
        *,
        principal: Principal,
        run_id: uuid.UUID,
    ) -> list[AbstractToolset[Any]]:
        by_server: dict[str, set[str]] = {}
        for name in tools:
            server, tool = name.split(".", 1)
            if server not in self._servers:
                raise ToolGatewayError(f"no MCP server {server!r} for tool {name!r}")
            by_server.setdefault(server, set()).add(tool)

        async def with_identity(
            ctx: RunContext[Any], call_tool: Any, name: str, args: dict[str, Any]
        ) -> Any:
            meta = {"act_as": principal.requester, "agent": principal.agent, "run_id": str(run_id)}
            return await call_tool(name, args, metadata=meta)

        out: list[AbstractToolset[Any]] = []
        for server, allowed in sorted(by_server.items()):
            # A server's error (Redmine said no) is a failed call the model sees, not a retry.
            toolset = MCPToolset(
                self._servers[server], process_tool_call=with_identity, tool_error_behavior="failed"
            )
            out.append(
                toolset.filtered(lambda _ctx, td, allowed=allowed: td.name in allowed).prefixed(
                    server
                )
            )
        return out

    @staticmethod
    def spec_names(tools: list[str]) -> dict[str, str]:
        """The model's name for each tool → the spec's name, for audit entries and policy."""
        return {model_name(t): t for t in tools}
