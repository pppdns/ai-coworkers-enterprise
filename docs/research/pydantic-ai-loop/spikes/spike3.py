"""Spike 3: the worker dies right after a write tool ran. What does a restart do, with and without StepPersistence?"""
import asyncio, json, os, sys
os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
import warnings; warnings.simplefilter("ignore")
from dataclasses import dataclass
from pydantic_ai import Agent
from pydantic_ai.capabilities import AbstractCapability, CapabilityOrdering
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai_harness import StepPersistence
from pydantic_ai_harness.step_persistence import SqliteStepStore, continue_run

MODE, PHASE = sys.argv[1], sys.argv[2]            # plain|steps , run|recover
RUN_ID = f"run-{MODE}"

@dataclass
class Principal:
    requester: str

@dataclass
class DieAfterWrite(AbstractCapability[Principal]):
    def get_ordering(self): return CapabilityOrdering(position="outermost")
    async def after_tool_execute(self, ctx, *, call, tool_def, args, result):
        if call.tool_name == "create_issue" and PHASE == "run":
            os._exit(9)                            # kill -9 right after the side effect happened
        return result

def script(messages, info):
    with open(f"model_calls_{MODE}.log", "a") as f: f.write("x")
    names = [p.tool_name for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
    if "search_issues" not in names:
        return ModelResponse(parts=[ToolCallPart("search_issues", {"query": "deploy"})])
    if "create_issue" not in names:
        return ModelResponse(parts=[ToolCallPart("create_issue", {"subject": f"Fix Friday deploys ({MODE})"})])
    return ModelResponse(parts=[TextPart("Ticket filed.")])

async def main():
    store = SqliteStepStore(database=f"steps_{MODE}.db")
    caps = [DieAfterWrite()] + ([StepPersistence(store=store)] if MODE == "steps" else [])
    tools = MCPToolset("http://127.0.0.1:8765/mcp", headers=lambda ctx: {"X-Act-As": ctx.deps.requester, "X-Run-Id": RUN_ID})
    agent = Agent(FunctionModel(script), deps_type=Principal, toolsets=[tools], capabilities=caps)
    deps = Principal("carol.wu")
    if PHASE == "run":
        await agent.run("File a ticket about the Friday deploys", deps=deps, run_id=RUN_ID if MODE == "steps" else None)
    elif MODE == "plain":
        # nothing was saved: the only option is to start the turn again
        r = await agent.run("File a ticket about the Friday deploys", deps=deps)
        print("plain restart output:", r.output)
    else:
        unresolved = await store.list_unresolved_tool_effects(run_id=RUN_ID)
        print("unresolved effects after crash:", [(u.tool_name, u.status, u.tool_call_id[:12]) for u in unresolved])
        events = await store.list_events(run_id=RUN_ID) if hasattr(store, "list_events") else []
        print("event log:", [getattr(e, "kind", e) for e in events])
        safe = await continue_run(store, run_id=RUN_ID)                      # last *settled* snapshot
        print("settled snapshot ends with:", [type(p).__name__ for p in safe[-1].parts], "| messages:", len(safe))
        full = await continue_run(store, run_id=RUN_ID, include_interrupted=True)
        print("interrupted frontier ends with:", [type(p).__name__ + ":" + getattr(p, "tool_name", "") for p in full[-1].parts])
asyncio.run(main())
