"""A secret that reaches a log line or a span is masked before it leaves the process (D13).

This is MS0's done-when test: a real Pydantic AI run, traced through the same pipeline the
app uses, and a log record through the app's formatter.
"""

import io
import json
import logging

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from coworkers_platform.telemetry import (
    JsonFormatter,
    build_tracer_provider,
    get_redactor,
    instrumentation,
)

SECRET = "sk-ant-api03-" + "Q7w8E9r0T1y2U3i4O5p6" * 3  # fake, in Anthropic's format
REGISTERED = "registered-only-value-7c1e"  # no known format: masked because it's registered


def _span_text(exporter: InMemorySpanExporter) -> str:
    dump = []
    for span in exporter.get_finished_spans():
        dump.append(span.name)
        dump.append(json.dumps(dict(span.attributes or {}), default=str))
        for event in span.events:
            dump.append(json.dumps(dict(event.attributes or {}), default=str))
        dump.append(span.status.description or "")
    return "\n".join(dump)


async def test_a_secret_in_a_run_never_reaches_the_exporter() -> None:
    get_redactor().register(REGISTERED, "secret")
    exporter = InMemorySpanExporter()
    provider = build_tracer_provider(
        service_name="test", project="test", exporter=exporter, batch=False
    )

    def script(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        returned = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not returned:
            return ModelResponse(parts=[ToolCallPart("lookup", {"password": REGISTERED})])
        return ModelResponse(parts=[TextPart(f"The key is {SECRET}")])

    agent = Agent(FunctionModel(script), capabilities=[instrumentation(provider)])

    @agent.tool_plain
    def lookup(password: str) -> dict[str, str]:
        return {"found": f"config has api key {SECRET}"}

    result = await agent.run(f"Use {SECRET} please")
    provider.force_flush()
    text = _span_text(exporter)

    assert SECRET in result.output  # the run itself still sees the value
    assert exporter.get_finished_spans(), "no spans exported"
    assert SECRET not in text
    assert REGISTERED not in text
    assert "[REDACTED:api_key:" in text  # the secret reached the spans and was replaced


async def test_a_runs_conversation_id_reaches_phoenix_as_its_session() -> None:
    # Phoenix groups a Mattermost thread's runs as one session by `session.id`, which
    # OpenInference maps from Pydantic AI's conversation ID. The redactor must let it through.
    exporter = InMemorySpanExporter()
    provider = build_tracer_provider(
        service_name="test", project="test", exporter=exporter, batch=False
    )
    agent = Agent(
        FunctionModel(lambda _m, _i: ModelResponse(parts=[TextPart("hi")])),
        capabilities=[instrumentation(provider)],
    )
    await agent.run("hello", conversation_id="q8rjz3k1ifbu7m6tnc5ex4wo9h")
    provider.force_flush()
    spans = exporter.get_finished_spans()
    agent_span = next(
        s for s in spans if (s.attributes or {}).get("openinference.span.kind") == "AGENT"
    )
    assert (agent_span.attributes or {}).get("session.id") == "q8rjz3k1ifbu7m6tnc5ex4wo9h"
    llm_span = next(
        s for s in spans if (s.attributes or {}).get("openinference.span.kind") == "LLM"
    )
    assert (llm_span.attributes or {}).get("session.id") == "q8rjz3k1ifbu7m6tnc5ex4wo9h"


def test_a_secret_in_a_log_line_is_masked() -> None:
    get_redactor().register(REGISTERED, "secret")
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    log = logging.getLogger("test.redaction")
    log.addHandler(handler)
    log.propagate = False
    try:
        log.warning("calling with %s", SECRET, extra={"token": "abc", "other": REGISTERED})
        try:
            raise RuntimeError(f"upstream said {SECRET}")
        except RuntimeError:
            log.exception("failed")
    finally:
        log.removeHandler(handler)

    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    raw = stream.getvalue()
    assert SECRET not in raw
    assert REGISTERED not in raw
    assert lines[0]["msg"].startswith("calling with [REDACTED:api_key:")
    assert lines[0]["token"].startswith("[REDACTED:token:")
    assert "[REDACTED:api_key:" in lines[1]["exc"]
