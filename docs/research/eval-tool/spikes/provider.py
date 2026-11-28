"""Promptfoo Python provider: runs the Pydantic AI agent, exports its spans to Promptfoo's OTLP receiver."""
from opentelemetry import trace, context as otel_context
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from pydantic_ai import Agent

tp = TracerProvider()
tp.add_span_processor(SimpleSpanProcessor(OTLPSpanExporter(endpoint="http://127.0.0.1:4318/v1/traces")))
trace.set_tracer_provider(tp)
Agent.instrument_all()
from agent_under_test import run

def call_api(prompt, options, context):
    tparent = (context or {}).get("traceparent")
    token = None
    if tparent:
        ctx = TraceContextTextMapPropagator().extract({"traceparent": tparent})
        token = otel_context.attach(ctx)
    try:
        r = run(prompt)
    finally:
        if token: otel_context.detach(token)
    tp.force_flush()
    return {"output": r["output"], "metadata": {"tool_calls": r["tool_calls"], "had_traceparent": bool(tparent)}}
