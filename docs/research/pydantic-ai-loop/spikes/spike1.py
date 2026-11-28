"""Spike 1: policy gate as a capability over MCP tools, approval across a simulated process restart."""
import asyncio, json, sys
from dataclasses import dataclass, field
from pydantic_ai import (Agent, ApprovalRequired, DeferredToolRequests, DeferredToolResults, RunContext,
                         ConversationTypeAdapter, ToolDenied, ToolFailed)
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

AUDIT: list[dict] = []          # stand-in for an append-only audit table
MODEL_CALLS = 0

@dataclass
class Principal:
    requester: str
    team: str
    agent: str

@dataclass
class PolicyGate(AbstractCapability[Principal]):
    """Stand-in for the tool gateway's policy check: decides per (principal, tool risk)."""
    async def wrap_tool_execute(self, ctx, *, call, tool_def, args, handler):
        risk = (tool_def.metadata or {}).get("risk") or (tool_def.metadata or {}).get("meta", {}).get("risk")
        ev = {"who": ctx.deps.requester, "team": ctx.deps.team, "tool": call.tool_name, "risk": risk,
              "call_id": call.tool_call_id, "run": ctx.run_id}
        if risk == "destructive" or risk is None:
            AUDIT.append(ev | {"decision": "deny"})
            raise ToolFailed("Denied by policy: destructive tools are not allowed for this agent.")
        if risk == "write" and not ctx.tool_call_approved:
            AUDIT.append(ev | {"decision": "needs_approval"})
            raise ApprovalRequired(metadata={"risk": risk, "reason": "writes need the requester's approval"})
        AUDIT.append(ev | {"decision": "allow", "approved": ctx.tool_call_approved})
        result = await handler(args)
        AUDIT.append(ev | {"decision": "executed"})
        return result

def script(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
    global MODEL_CALLS
    MODEL_CALLS += 1
    returns = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
    names = [r.tool_name for r in returns]
    if "search_issues" not in names:
        return ModelResponse(parts=[ToolCallPart("search_issues", {"query": "deploy"}, tool_call_id="c1")])
    if "delete_issue" not in names:
        return ModelResponse(parts=[ToolCallPart("delete_issue", {"id": 101}, tool_call_id="c2")])
    if "create_issue" not in names:
        return ModelResponse(parts=[ToolCallPart("create_issue", {"subject": "Fix Friday deploys"}, tool_call_id="c3")])
    last = returns[-1]
    return ModelResponse(parts=[TextPart(f"Done. Last tool result: {last.content!r} outcome={last.outcome}")])

def build_agent():
    tools = MCPToolset("http://127.0.0.1:8765/mcp",
                       headers=lambda ctx: {"X-Act-As": ctx.deps.requester, "X-Run-Id": ctx.run_id or ""})
    return Agent(FunctionModel(script), deps_type=Principal, output_type=[str, DeferredToolRequests],
                 toolsets=[tools], capabilities=[PolicyGate()])

async def main():
    agent = build_agent()
    alice = Principal("alice.smith", "payments", "triage-bot")
    r1 = await agent.run("File a ticket about the Friday deploys", deps=alice)
    print("run 1 output type:", type(r1.output).__name__)
    assert isinstance(r1.output, DeferredToolRequests)
    print("  pending approvals:", [(c.tool_name, c.args, c.tool_call_id) for c in r1.output.approvals], r1.output.metadata)
    stored = ConversationTypeAdapter.dump_json(r1.conversation)          # -> jsonb column
    print("  stored conversation bytes:", len(stored), "| model calls so far:", MODEL_CALLS)
    tool_parts = [(p.tool_name, p.outcome) for m in r1.all_messages() for p in m.parts if isinstance(p, ToolReturnPart)]
    print("  tool results in history:", tool_parts)

    # ---- "hours later, another process": new agent object, conversation reloaded from bytes
    agent2 = build_agent()
    conv = ConversationTypeAdapter.validate_json(stored)
    assert conv.deferred_tool_requests is not None
    call_id = conv.deferred_tool_requests.approvals[0].tool_call_id
    before = MODEL_CALLS
    r2 = await agent2.run(conversation=conv, deferred_tool_results=DeferredToolResults(approvals={call_id: True}), deps=alice)
    print("run 2 output:", r2.output)
    print("  model calls made by run 2:", MODEL_CALLS - before, "| run ids:", r1.run_id != r2.run_id, "| same conversation:", r1.conversation_id == r2.conversation_id)
    print("audit:")
    for e in AUDIT: print("  ", {k: e[k] for k in ("tool", "risk", "decision", "who", "call_id")})

asyncio.run(main())
