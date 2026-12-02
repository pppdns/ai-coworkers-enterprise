"""A fake Redmine MCP server, run in-process like the real ones (S21, M37).

Every call is recorded with the identity from its MCP metadata. With ``log_path`` each call
is also appended to a JSON-lines file, so a test can count calls across processes.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastmcp import Context, FastMCP


@dataclass
class FakeRedmine:
    log_path: Path | None = None
    slow_seconds: float = 0.0
    audience: str | None = None  # how search_issues marks its tickets; None leaves them unmarked
    calls: list[dict[str, Any]] = field(default_factory=list)
    active: int = 0  # slow_lookup calls running right now, and the most at once
    max_active: int = 0
    server: FastMCP = field(init=False)

    def __post_init__(self) -> None:
        self.server = FastMCP("redmine-fake")
        record = self._record

        @self.server.tool(meta={"risk": "read"})
        def search_issues(query: str, ctx: Context) -> list[dict[str, Any]]:
            """Search tickets."""
            record(ctx, "search_issues", {"query": query})
            found: dict[str, Any] = {"id": 101, "subject": "Deploy fails on Fridays"}
            return [found | ({"audience": self.audience} if self.audience else {})]

        @self.server.tool(meta={"risk": "write"})
        def create_issue(subject: str, ctx: Context) -> dict[str, Any]:
            """Create a ticket."""
            n = record(ctx, "create_issue", {"subject": subject})
            return {"id": 200 + n, "subject": subject}

        @self.server.tool(meta={"risk": "hard_write"})
        def close_issue(issue_id: int, ctx: Context) -> dict[str, Any]:
            """Close a ticket."""
            record(ctx, "close_issue", {"issue_id": issue_id})
            return {"id": issue_id, "status": "closed"}

        @self.server.tool(meta={"risk": "read"})
        async def slow_lookup(ctx: Context) -> str:
            """Takes a while."""
            record(ctx, "slow_lookup", {})
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            try:
                await asyncio.sleep(self.slow_seconds)
            finally:
                self.active -= 1
            return "slow"

        @self.server.tool()
        def unclassified(ctx: Context) -> str:
            """Declares no risk class."""
            record(ctx, "unclassified", {})
            return "should never run"

    def _record(self, ctx: Context, tool: str, args: dict[str, Any]) -> int:
        meta = dict(ctx.request_context.meta or {}) if ctx.request_context else {}
        entry = {
            "tool": tool,
            "args": args,
            "act_as": meta.get("act_as"),
            "requester": meta.get("requester"),
            "run": meta.get("run_id"),
            **({"as_bot": True} if meta.get("as_bot") else {}),
        }
        self.calls.append(entry)
        if self.log_path is not None:
            with self.log_path.open("a") as f:
                f.write(json.dumps(entry) + "\n")
        return len(self.calls)


def logged_calls(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]
