"""Spike 2: YAML spec + custom capabilities, redaction guardrail on MCP results, OTel spans to a plain exporter."""
import asyncio, json, os
os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
from dataclasses import dataclass, field
from typing import Any
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic_ai import Agent, AgentSpec, ApprovalRequired, DeferredToolRequests, ToolFailed
from pydantic_ai.capabilities import AbstractCapability, CapabilityOrdering, Instrumentation
from pydantic_ai.models.instrumented import InstrumentationSettings
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai_harness.guardrails import ToolGuardrail, ToolResultInfo
from pydantic_ai_harness import GuardrailResult
from pydantic_ai_harness.guardrails.detectors import for_tool_result_text, redact_secrets

def scrub(info: ToolResultInfo) -> GuardrailResult:
    """Structured MCP results: redact every string leaf with the built-in detector."""
    def walk(v):
        if isinstance(v, str):
            verdict = redact_secrets(v)
            return verdict.replacement if verdict.action == "replace" else v
        if isinstance(v, dict): return {k: walk(x) for k, x in v.items()}
        if isinstance(v, list): return [walk(x) for x in v]
        return v
    cleaned = walk(info.result)
    return GuardrailResult.replace(cleaned) if cleaned != info.result else GuardrailResult.allow()

@dataclass
class Principal:
    requester: str
    team: str

AUDIT: list[dict] = []

@dataclass
class PolicyGate(AbstractCapability[Principal]):
    approve_risk: list[str] = field(default_factory=list)
    def get_ordering(self): return CapabilityOrdering(position="outermost")
    async def wrap_tool_execute(self, ctx, *, call, tool_def, args, handler):
        risk = ((tool_def.metadata or {}).get("meta") or {}).get("risk")
        if risk in self.approve_risk and not ctx.tool_call_approved:
            raise ApprovalRequired(metadata={"risk": risk})
        return await handler(args)

@dataclass
class AuditLog(AbstractCapability[Principal]):
    async def after_tool_execute(self, ctx, *, call, tool_def, args, result):
        AUDIT.append({"team": ctx.deps.team, "who": ctx.deps.requester, "tool": call.tool_name, "result": str(result)[:120]})
        return result
    async def after_model_request(self, ctx, *, request_context, response):
        AUDIT.append({"team": ctx.deps.team, "model": response.model_name, "in": response.usage.input_tokens, "out": response.usage.output_tokens})
        return response

SEEN_BY_MODEL: list[str] = []
def script(messages, info):
    rets = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
    if not rets:
        return ModelResponse(parts=[ToolCallPart("search_issues", {"query": "deploy"}, tool_call_id="c1")])
    SEEN_BY_MODEL.append(json.dumps(rets[-1].content))
    SEEN_BY_MODEL.append("INSTRUCTIONS: " + (info.instructions or ""))
    return ModelResponse(parts=[TextPart("Found ticket 101.")])

async def main():
    exporter = InMemorySpanExporter()
    provider = TracerProvider(); provider.add_span_processor(SimpleSpanProcessor(exporter))
    spec = AgentSpec.from_file("agent.yaml")
    # allowlist check a platform would do before trusting a spec from the config repo
    allowed = {"PolicyGate", "AuditLog", "Thinking"}
    assert {c.name for c in spec.capabilities} <= allowed, "spec names a capability that is not allowed"
    agent = Agent.from_spec(spec, deps_type=Principal, output_type=[str, DeferredToolRequests],
                            custom_capability_types=[PolicyGate, AuditLog])
    tools = MCPToolset("http://127.0.0.1:8765/mcp", headers=lambda ctx: {"X-Act-As": ctx.deps.requester})
    r = await agent.run("any deploy tickets?", model=FunctionModel(script), deps=Principal("bob.jones", "payments"),
                        toolsets=[tools],                                     # per-run toolset
                        capabilities=[ToolGuardrail(result_guard=scrub),
                                      Instrumentation(InstrumentationSettings(tracer_provider=provider, include_content=True))])
    print("output:", r.output)
    print("model saw tool result:", SEEN_BY_MODEL[0])
    print("model saw:", SEEN_BY_MODEL[1].strip())
    print("audit:", AUDIT)
    print("spans:")
    for s in exporter.get_finished_spans():
        attrs = dict(s.attributes or {})
        leak = [k for k, v in attrs.items() if "SECRETSECRET" in str(v)]
        print(f"   {s.name:32s} keys={sorted(k for k in attrs if k.startswith('gen_ai'))[:6]} secret_in={leak}")
asyncio.run(main())
