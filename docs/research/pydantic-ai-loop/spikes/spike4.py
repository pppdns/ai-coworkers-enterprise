"""Spike 4: same crash as spike 3, but the run is a pgtask task with PGTaskDurability (Postgres only)."""
import asyncio, os, sys
os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
import warnings; warnings.simplefilter("ignore")
from dataclasses import dataclass
from pgtask import Client, Task, TaskRegistry, Worker
from pydantic_ai import Agent
from pydantic_ai.capabilities import AbstractCapability, CapabilityOrdering
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai_harness.pgtask import PGTaskDurability

DSN = "postgresql://postgres:spike@127.0.0.1:55432/agents"
PHASE = sys.argv[1]

@dataclass
class Principal:
    requester: str

@dataclass
class DieAfterWrite(AbstractCapability[Principal]):
    def get_ordering(self): return CapabilityOrdering(position="outermost")
    async def after_tool_execute(self, ctx, *, call, tool_def, args, result):
        if call.tool_name == "create_issue" and not os.path.exists("crashed.flag"):
            open("crashed.flag", "w").close()
            os._exit(9)
        return result

def script(messages, info):
    with open("model_calls_pgtask.log", "a") as f: f.write("x")
    names = [p.tool_name for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
    if "search_issues" not in names:
        return ModelResponse(parts=[ToolCallPart("search_issues", {"query": "deploy"})])
    if "create_issue" not in names:
        return ModelResponse(parts=[ToolCallPart("create_issue", {"subject": "Fix Friday deploys (pgtask)"})])
    return ModelResponse(parts=[TextPart("Ticket filed.")])

tasks = TaskRegistry(queue_name="agents")
tools = MCPToolset("http://127.0.0.1:8765/mcp", id="redmine",
                   headers=lambda ctx: {"X-Act-As": ctx.deps.requester, "X-Run-Id": "run-pgtask"})
agent = Agent(FunctionModel(script), name="triage", deps_type=Principal, toolsets=[tools],
              capabilities=[DieAfterWrite(), PGTaskDurability()])

@tasks.task("handle_mention")
async def handle_mention(task: Task, payload: dict[str, str]) -> dict[str, str]:
    r = await agent.run(payload["prompt"], deps=Principal(payload["requester"]))
    return {"output": r.output}

async def main():
    client = await Client.connect(DSN)
    if PHASE == "enqueue":
        await client.migrate()
        h = await client.enqueue(handle_mention.request({"prompt": "File a ticket about Friday deploys", "requester": "dave.kim"}))
        print("enqueued", h)
        return
    worker = Worker(DSN, tasks, poll_interval=1.0, lease_duration=3.0, shutdown_grace=1.0)
    t = asyncio.create_task(worker.run())
    await asyncio.sleep(float(sys.argv[2]))
    t.cancel()
asyncio.run(main())
