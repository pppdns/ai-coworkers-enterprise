"""Contract tests against the seeded Wiki.js (M36 layer check): what the server does is what
Wiki.js lets the requester do (S4, D4).

They act as the development seed's people (``dev/seed/people.yaml``): ``tobias.brandt``
(Ingest), a member of the throwaway place ``scripts/test-layer mcp-wikijs`` makes, and
``julia.becker`` (Sales), outside it.

KIT: mirror another connector's contract tests: the member reads and writes there, the
outsider is refused the same way whether the object exists or not, an unknown login has no
account, and a restricted seed object stays hidden from someone outside its audience. For a
``checked`` connector, add the permission canary: for seed objects and people inside and
outside their audience, the server's answer equals the tool's own, asked as that person.
"""

from __future__ import annotations

import os
from typing import Any

import pytest
from coworkers_mcp_wikijs import build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

pytestmark = pytest.mark.wikijs

MEMBER, OUTSIDER = "tobias.brandt", "julia.becker"


async def _call(tool: str, args: dict[str, Any], login: str) -> Any:
    server = build_server(
        os.environ["COWORKERS_TEST_WIKIJS_URL"], os.environ["COWORKERS_TEST_WIKIJS_TOKEN"]
    )
    async with Client(server) as client:
        result = await client.call_tool(
            tool, args, meta={"act_as": login, "agent": "contract-test", "run_id": "t"}
        )
    content = result.structured_content or {}
    return content.get("result", content)


async def test_an_unknown_login_is_refused() -> None:
    with pytest.raises(ToolError):
        await _call("search", {"query": "anything"}, "nobody.at.all")
