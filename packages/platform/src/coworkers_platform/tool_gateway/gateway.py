"""Builds an agent's toolsets from its spec's ``tools`` list, one MCP server per system (M4).

The platform's servers run in the worker process (S21) and get the requester and the run in
each call's MCP metadata, set here and never by the model. A team's remote servers (M45) are
reached over HTTPS, get no identity, and have their risk and audience stamped from the team's
config, whatever they claim themselves.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Self

from pydantic_ai import RunContext
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.toolsets import AbstractToolset, ToolsetTool, WrapperToolset

from coworkers_platform.identity import Principal
from coworkers_platform.management import RemoteServer

log = logging.getLogger(__name__)

# What ``MCPToolset`` connects to for a remote server: its URL, or in tests a server object.
Connect = Callable[[str, RemoteServer], Any]
REMOTE_INIT_TIMEOUT = 10.0  # seconds to connect and initialize; then it's left out of the run


def _by_url(_name: str, server: RemoteServer) -> Any:
    return server.url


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


def stamped(name: str, server: RemoteServer, allowed: set[str]) -> Any:
    """A prepare function: only the tools the config lists and the spec names, each with the
    config's risk class and audience in place of any ``meta`` the server sent. Other metadata,
    such as ``task``, is kept for the MCP client."""

    async def prepare(_ctx: RunContext[Any], defs: list[ToolDefinition]) -> list[ToolDefinition]:
        meta = {"audience": server.audience}
        # No tools at all means the server wasn't reached, which Unreachable already logs.
        if defs and (missing := allowed - {td.name for td in defs}):
            log.warning(
                "remote MCP server no longer offers listed tools",
                extra={"server": name, "tools": sorted(missing)},
            )
        return [
            replace(
                td, metadata={**(td.metadata or {}), "meta": meta | {"risk": server.risk(td.name)}}
            )
            for td in defs
            if td.name in allowed and td.name in server.tools
        ]

    return prepare


@dataclass
class Unreachable(WrapperToolset[Any]):
    """A remote server that can't be reached leaves the run without its tools, so the agent
    still answers from its other sources, instead of the whole run failing (M45)."""

    server: str = ""
    _down: bool = field(default=False, init=False)
    _entered: bool = field(default=False, init=False)

    def _drop(self, e: BaseException) -> None:
        self._down = True
        log.warning(
            "remote MCP server unreachable; the run goes on without it",
            extra={"server": self.server, "error": repr(e)},
        )

    async def __aenter__(self) -> Self:
        if not self._down:
            try:
                await self.wrapped.__aenter__()
                self._entered = True
            except Exception as e:  # noqa: BLE001 - any failure to connect drops the server
                self._drop(e)
        return self

    async def __aexit__(self, *args: object) -> bool | None:
        if not self._entered:
            return None
        self._entered = False
        return await self.wrapped.__aexit__(*args)

    async def get_tools(self, ctx: RunContext[Any]) -> dict[str, ToolsetTool[Any]]:
        if self._down:
            return {}
        try:
            return await self.wrapped.get_tools(ctx)
        except Exception as e:  # noqa: BLE001
            if not self._entered:
                self._drop(e)  # it never connected: leave it out for the run
            else:  # once connected, a failed listing costs only this step
                log.warning(
                    "remote MCP server didn't list its tools; this step goes on without them",
                    extra={"server": self.server, "error": repr(e)},
                )
            return {}


class ToolGateway:
    def __init__(self, servers: Mapping[str, Any], *, connect: Connect = _by_url) -> None:
        """``servers`` maps a server name to what MCPToolset connects to (an in-process
        FastMCP server object, S21). ``connect`` gives what a team's remote server connects
        to: its URL, or in tests a fake."""
        self._servers = dict(servers)
        self._connect = connect

    def toolsets(
        self,
        tools: list[str],
        *,
        principal: Principal,
        run_id: uuid.UUID,
        remote: Mapping[str, RemoteServer] | None = None,
    ) -> list[AbstractToolset[Any]]:
        """``remote`` holds the run's team's remote servers that ``tools`` name (M45)."""
        remote = remote or {}
        by_server: dict[str, set[str]] = {}
        for name in tools:
            server, tool = name.split(".", 1)
            if server in remote:
                if tool not in remote[server].tools:
                    raise ToolGatewayError(
                        f"{name!r} isn't among the tools of the team's MCP server {server!r}"
                    )
            elif server not in self._servers:
                raise ToolGatewayError(f"no MCP server {server!r} for tool {name!r}")
            by_server.setdefault(server, set()).add(tool)

        async def with_identity(
            ctx: RunContext[Any], call_tool: Any, name: str, args: dict[str, Any]
        ) -> Any:
            meta = {"act_as": principal.requester, "agent": principal.agent, "run_id": str(run_id)}
            return await call_tool(name, args, metadata=meta)

        out: list[AbstractToolset[Any]] = []
        for server, allowed in sorted(by_server.items()):
            if server in remote:
                config = remote[server]
                # No process_tool_call: the requester, agent and run never leave Foo.
                client = MCPToolset(
                    self._connect(server, config),
                    id=f"remote-{server}",
                    tool_error_behavior="failed",
                    init_timeout=REMOTE_INIT_TIMEOUT,
                )
                guarded = Unreachable(client, server=server)
                out.append(guarded.prepared(stamped(server, config, allowed)).prefixed(server))
                continue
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
