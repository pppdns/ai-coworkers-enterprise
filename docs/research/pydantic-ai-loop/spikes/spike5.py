"""Spike 5: send a Pydantic AI run's OpenTelemetry spans to Arize Phoenix over OTLP and see what it shows."""
import asyncio, os
os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
from dataclasses import dataclass
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from pydantic_ai import Agent
from pydantic_ai.capabilities import Instrumentation
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.instrumented import InstrumentationSettings
from pydantic_ai_harness import GuardrailResult
from pydantic_ai_harness.guardrails import ToolGuardrail, ToolResultInfo
from pydantic_ai_harness.guardrails.detectors import redact_secrets

PHOENIX = os.environ.get("PHOENIX", "http://127.0.0.1:16006")
MODE = os.environ.get("MODE", "plain")   # plain | v6 | oi

@dataclass
class Principal:
    requester: str
    team: str

def scrub(info: ToolResultInfo) -> GuardrailResult:
    def walk(v):
        if isinstance(v, str):
            verdict = redact_secrets(v)
            return verdict.replacement if verdict.action == "replace" else v
        if isinstance(v, dict): return {k: walk(x) for k, x in v.items()}
        if isinstance(v, list): return [walk(x) for x in v]
        return v
    cleaned = walk(info.result)
    return GuardrailResult.replace(cleaned) if cleaned != info.result else GuardrailResult.allow()

def script(messages, info):
    rets = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
    if not rets:
        return ModelResponse(parts=[ToolCallPart("search_issues", {"query": "deploy"}, tool_call_id="c1")])
    return ModelResponse(parts=[TextPart("Found ticket 101: Deploy fails on Fridays.")])

async def main():
    provider = TracerProvider(resource=Resource.create({"service.name": "foo-platform-spike",
                                                        "openinference.project.name": f"spike-{MODE}"}))
    if MODE == "oi":
        from openinference.instrumentation.pydantic_ai import OpenInferenceSpanProcessor
        provider.add_span_processor(OpenInferenceSpanProcessor())
    provider.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter(endpoint=f"{PHOENIX}/v1/traces", headers={"Authorization": "Bearer " + os.environ["PHOENIX_ADMIN_SECRET"]})))
    tools = MCPToolset("http://127.0.0.1:8765/mcp", headers=lambda ctx: {"X-Act-As": ctx.deps.requester})
    agent = Agent(FunctionModel(script), name="triage-bot", deps_type=Principal, toolsets=[tools],
                  instructions="You are the triage coworker for the payments team.",
                  capabilities=[ToolGuardrail(result_guard=scrub),
                                Instrumentation(InstrumentationSettings(tracer_provider=provider, include_content=True, version=6 if MODE == "v6" else 5))])
    r = await agent.run("Any deploy tickets?", deps=Principal("erin.lee", "payments"))
    print("output:", r.output)
    provider.force_flush(); provider.shutdown()
asyncio.run(main())
