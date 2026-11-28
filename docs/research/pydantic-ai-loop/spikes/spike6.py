"""Spike 6: an in-process MCP server and our own save hook.

(a) Does per-call metadata carry the requester to an in-process FastMCP server, with no HTTP headers?
(b) Our own capability saves the messages after every node. The worker is killed; what does a restart do?

Usage: [FOLD=0] spike6.py <die> run|recover
  die: after_write (killed during the write's tool call) | before_final (killed after that step was saved)
  FOLD=0 saves ctx.messages only, which loses the tool results of the step just finished.
"""
import asyncio, json, os, sys
os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
import warnings; warnings.simplefilter("ignore")
from dataclasses import dataclass
from fastmcp import Context, FastMCP
from pydantic_ai import Agent, ModelRequestNode
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import ModelMessagesTypeAdapter, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

DIE, PHASE = sys.argv[1], sys.argv[2]
FOLD = os.environ.get("FOLD", "1") == "1"   # FOLD=0: save ctx.messages only
STATE, CALLS, MODEL = f"state_{DIE}.json", f"calls_{DIE}.log", f"model_{DIE}.log"

# ---- the MCP server: its own module in real code, never imports the platform
mcp = FastMCP("redmine-fake")

def record(ctx: Context, tool: str, **args):
    meta = ctx.request_context.meta
    meta = dict(meta) if meta else {}
    with open(CALLS, "a") as f:
        f.write(json.dumps({"tool": tool, "args": args, "act_as": meta.get("act_as"), "run": meta.get("run_id")}) + "\n")

@mcp.tool(annotations={"readOnlyHint": True}, meta={"risk": "read"})
def search_issues(query: str, ctx: Context) -> list[dict]:
    """Search tickets."""
    record(ctx, "search_issues", query=query)
    return [{"id": 101, "subject": "Deploy fails on Fridays"}]

@mcp.tool(meta={"risk": "write"})
def create_issue(subject: str, ctx: Context) -> dict:
    """Create a ticket."""
    record(ctx, "create_issue", subject=subject)
    return {"id": 202, "subject": subject}

# ---- the platform side
@dataclass
class Principal:
    requester: str
    run_id: str

@dataclass
class SaveState(AbstractCapability[Principal]):
    """Stand-in for the run-state writer: overwrite the saved messages after every node."""
    async def after_node_run(self, ctx, *, node, result):
        messages = list(ctx.messages)
        # After a tools node, the tool results aren't in ctx.messages yet: they ride on the next node's request.
        if FOLD and isinstance(result, ModelRequestNode):
            messages.append(result.request)
        with open(STATE, "wb") as f:
            f.write(ModelMessagesTypeAdapter.dump_json(messages))
        print(f"  saved after {type(node).__name__}: {len(messages)} messages", flush=True)
        return result

@dataclass
class Die(AbstractCapability[Principal]):
    async def after_tool_execute(self, ctx, *, call, tool_def, args, result):
        if DIE == "after_write" and call.tool_name == "create_issue" and PHASE == "run":
            os._exit(9)                       # the write happened, its result was never saved
        return result
    async def before_model_request(self, ctx, request_context):
        returns = [p.tool_name for m in ctx.messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if DIE == "before_final" and "create_issue" in returns and PHASE == "run":
            os._exit(9)                       # the write and its result were saved; die before the last model call
        return request_context

def script(messages, info):
    with open(MODEL, "a") as f: f.write("x")
    names = [p.tool_name for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
    if "search_issues" not in names:
        return ModelResponse(parts=[ToolCallPart("search_issues", {"query": "deploy"})])
    if "create_issue" not in names:
        return ModelResponse(parts=[ToolCallPart("create_issue", {"subject": "Fix Friday deploys"})])
    return ModelResponse(parts=[TextPart("Ticket filed.")])

async def with_identity(ctx, call_tool, name, tool_args):
    # identity travels in the call's _meta, set by the platform; the model only controls tool_args
    return await call_tool(name, tool_args, metadata={"act_as": ctx.deps.requester, "run_id": ctx.deps.run_id})

async def main():
    tools = MCPToolset(mcp, process_tool_call=with_identity)          # in-process: no URL, no subprocess
    agent = Agent(FunctionModel(script), deps_type=Principal, toolsets=[tools], capabilities=[SaveState(), Die()])
    deps = Principal("carol.wu", f"run-{DIE}")
    if PHASE == "run":
        await agent.run("File a ticket about the Friday deploys", deps=deps)
    else:
        saved = ModelMessagesTypeAdapter.validate_json(open(STATE, "rb").read())
        print("saved state ends with:", [type(p).__name__ + ":" + getattr(p, "tool_name", "") for p in saved[-1].parts])
        r = await agent.run(message_history=saved, deps=deps)        # no new prompt
        print("output:", r.output)
    print("model calls so far:", len(open(MODEL).read()))

asyncio.run(main())
