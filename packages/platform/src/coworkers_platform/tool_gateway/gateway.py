"""Builds an agent's toolsets from its resolved tools, one MCP server per connector (M4).

The platform's servers run in the worker process (S21) and get the requester and the run in
each call's MCP metadata, set here and never by the model: ``act_as`` is the requester's account
in that server's tool, and ``requester`` their chat login, the platform's name for them (D38).
A run nobody asked for, such as a scheduled one, acts as the agent's bot's own account there,
marked ``as_bot`` so the server keeps the bot's writes inside its own projects and repos (D40).
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.toolsets import AbstractToolset

from coworkers_platform.identity import AccountError, Accounts, Principal, SameLogin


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
    def __init__(self, servers: Mapping[str, Any], accounts: Accounts | None = None) -> None:
        """``servers`` maps a server name, its connector's, to what MCPToolset connects to (an
        in-process FastMCP server object, S21). ``accounts`` finds the requester's account in
        each tool (D38); without it the login is the account everywhere."""
        self._servers = dict(servers)
        self._accounts = accounts or SameLogin()

    def toolsets(
        self,
        tools: list[str],
        *,
        principal: Principal,
        run_id: uuid.UUID,
        bot: str | None = None,
    ) -> list[AbstractToolset[Any]]:
        """``bot`` is the agent's bot, whose own account a run without a requester acts as."""
        by_server: dict[str, set[str]] = {}
        for name in tools:
            server, tool = name.split(".", 1)
            if server not in self._servers:
                raise ToolGatewayError(f"no MCP server {server!r} for tool {name!r}")
            by_server.setdefault(server, set()).add(tool)

        def with_identity(server: str) -> Any:
            async def call(
                ctx: RunContext[Any], call_tool: Any, name: str, args: dict[str, Any]
            ) -> Any:
                requester, act_as, as_bot = principal.requester, None, False
                if requester is not None:
                    try:
                        act_as = await self._accounts.account(server, requester)
                    except AccountError as e:
                        raise ToolFailed(f"couldn't look up the requester's account: {e}") from e
                    # Never the login instead: in this tool it may be someone else's (D38).
                    if act_as is None:
                        raise ToolFailed(f"the requester has no account in {server}")
                elif bot is not None:
                    try:
                        act_as = await self._accounts.bot_account(server, bot)
                    except AccountError as e:
                        raise ToolFailed(f"couldn't look up the bot's account: {e}") from e
                    if act_as is None:
                        raise ToolFailed(f"the bot {bot} has no account in {server}")
                    as_bot = True
                meta = {
                    "act_as": act_as,
                    "requester": requester,
                    "agent": principal.agent,
                    "bot": bot,  # whose own account writes where a tool can't act as anyone
                    "run_id": str(run_id),
                    **({"as_bot": True} if as_bot else {}),
                }
                return await call_tool(name, args, metadata=meta)

            return call

        out: list[AbstractToolset[Any]] = []
        for server, allowed in sorted(by_server.items()):
            # A server's error (Redmine said no) is a failed call the model sees, not a retry.
            toolset = MCPToolset(
                self._servers[server],
                process_tool_call=with_identity(server),
                tool_error_behavior="failed",
            )
            out.append(
                toolset.filtered(lambda _ctx, td, allowed=allowed: td.name in allowed).prefixed(
                    server
                )
            )
        return out

    async def other_accounts(self, requester: str, tools: Sequence[str]) -> dict[str, str]:
        """Server → the requester's account there, for the servers of ``tools`` where it's another
        login, so the model can tell their own work in results (D38). An email (BookStack's
        accounts) isn't how results name people, and naming one for everyone only adds noise
        the model acts on (an eval showed it); a tool without an account, or that doesn't
        answer, is left out too: its calls fail with the reason."""
        out: dict[str, str] = {}
        for server in sorted({name.split(".", 1)[0] for name in tools} & self._servers.keys()):
            try:
                account = await self._accounts.account(server, requester)
            except AccountError:
                continue
            if account is not None and account != requester and "@" not in account:
                out[server] = account
        return out

    @staticmethod
    def spec_names(tools: list[str]) -> dict[str, str]:
        """The model's name for each tool → the spec's name, for audit entries and policy."""
        return {model_name(t): t for t in tools}
