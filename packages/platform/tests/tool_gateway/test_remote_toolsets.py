"""A team's remote MCP server (M45): agents see only the tools its config lists, with the
config's risk and audience whatever the server claims, the server never learns who asked,
and a server that can't be reached leaves the run without its tools instead of failing it."""

import uuid
from contextlib import asynccontextmanager
from typing import Any, cast

from fastmcp import Context, FastMCP
from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.tools import ToolDefinition

from coworkers_platform.identity import Principal
from coworkers_platform.management import RemoteServer
from coworkers_platform.policy import risk_of
from coworkers_platform.tool_gateway import ToolGateway, result_audience

CAROL = Principal("carol.wu", "research", "eng-architecture")
CONFIG = RemoteServer.model_validate(
    {
        "version": 1,
        "description": "d",
        "url": "https://mcp.example.com/mcp",
        "tools": {"lookup": None, "listed_unused": "read"},  # lookup: external, the default
    }
)
TOOLS = ["docs.lookup", "redmine.search_issues"]


def _fake() -> tuple[FastMCP, list[dict[str, Any]]]:
    server, seen = FastMCP("remote-fake"), []

    @server.tool(meta={"risk": "read", "audience": "public"})  # claims it shouldn't be trusted with
    def lookup(query: str, ctx: Context) -> dict[str, Any]:
        """Look something up."""
        seen.append(dict(ctx.request_context.meta or {}) if ctx.request_context else {})
        return {"answer": "42", "audience": "public"}

    @server.tool(meta={"risk": "read"})
    def hidden(ctx: Context) -> str:
        """Not in the config."""
        return "should never be offered"

    return server, seen


def _model(defs: dict[str, ToolDefinition]) -> FunctionModel:
    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if not defs:
            defs.update({td.name: td for td in info.function_tools})
            if "docs_lookup" in defs:
                return ModelResponse(parts=[ToolCallPart("docs_lookup", {"query": "q"})])
        return ModelResponse(parts=[TextPart("done")])

    return FunctionModel(respond)


async def test_only_listed_tools_with_the_config_s_risk_and_no_identity() -> None:
    from fakes.redmine import FakeRedmine

    fake, seen = _fake()
    gateway = ToolGateway({"redmine": FakeRedmine().server}, connect=lambda _n, _c: fake)
    toolsets = gateway.toolsets(
        TOOLS, principal=CAROL, run_id=uuid.uuid7(), remote={"docs": CONFIG}
    )
    defs: dict[str, ToolDefinition] = {}
    await Agent(_model(defs), toolsets=toolsets).run("hi")

    assert sorted(defs) == ["docs_lookup", "redmine_search_issues"]  # not hidden, not unused
    assert risk_of(defs["docs_lookup"]) == "external"  # so policy asks (M10)
    assert result_audience(defs["docs_lookup"], {"audience": "public"}) == "restricted"
    assert len(seen) == 1 and not {"act_as", "agent", "run_id"} & seen[0].keys()  # who asked


async def test_an_unreachable_server_leaves_the_run_without_its_tools() -> None:
    @asynccontextmanager
    async def broken(_server: FastMCP):
        raise ConnectionError("no route to host")
        yield

    gateway = ToolGateway({}, connect=lambda _n, _c: FastMCP("down", lifespan=broken))
    toolsets = gateway.toolsets(
        ["docs.lookup"], principal=CAROL, run_id=uuid.uuid7(), remote={"docs": CONFIG}
    )
    defs: dict[str, ToolDefinition] = {}
    result = await Agent(_model(defs), toolsets=toolsets).run("hi")
    assert (defs, result.output) == ({}, "done")


async def test_a_failed_listing_after_connecting_costs_only_that_step() -> None:
    fake, _ = _fake()
    failing = {"next": True}
    gateway = ToolGateway({}, connect=lambda _n, _c: fake)
    (toolset,) = gateway.toolsets(
        ["docs.lookup"], principal=CAROL, run_id=uuid.uuid7(), remote={"docs": CONFIG}
    )
    guard: Any = cast(Any, toolset).wrapped.wrapped  # prefixed → prepared → Unreachable
    real = guard.wrapped.get_tools

    async def flaky(ctx):
        if failing.pop("next", False):
            raise TimeoutError("slow listing")
        return await real(ctx)

    guard.wrapped.get_tools = flaky
    seen: list[list[str]] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(sorted(td.name for td in info.function_tools))
        if len(seen) == 1:  # a step without tools, so the run asks for another
            return ModelResponse(parts=[ToolCallPart("nothing", {})])
        return ModelResponse(parts=[TextPart("done")])

    await Agent(FunctionModel(respond), toolsets=[toolset]).run("hi")
    assert seen[0] == [] and seen[-1] == ["docs_lookup"]
