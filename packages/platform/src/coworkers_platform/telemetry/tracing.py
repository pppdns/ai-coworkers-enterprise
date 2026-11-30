"""OpenTelemetry tracing to Arize Phoenix, redacted before export (D13, M25).

Pipeline, in order: Arize's OpenInference processor fills in the attributes Phoenix shows
(model replies, tool results; see docs/decisions/tracing-ui.md), then a batch processor hands
finished spans to :class:`RedactingSpanExporter`, which masks every attribute, event and
status message before the real exporter sees them.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from openinference.instrumentation.pydantic_ai import OpenInferenceSpanProcessor
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import Event, ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.trace import Link, Status
from pydantic_ai.capabilities import Instrumentation
from pydantic_ai.models.instrumented import InstrumentationSettings

from coworkers_platform.telemetry.redaction import Redactor, get_redactor


class RedactingSpanExporter(SpanExporter):
    """Wraps an exporter and hands it copies of the spans with secrets masked."""

    def __init__(self, inner: SpanExporter, redactor: Redactor | None = None) -> None:
        self._inner = inner
        self._redactor = redactor or get_redactor()

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        return self._inner.export([self._redact_span(s) for s in spans])

    def shutdown(self) -> None:
        self._inner.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self._inner.force_flush(timeout_millis)

    def _attrs(self, attributes: Any) -> dict[str, Any]:
        return {k: self._value(k, v) for k, v in (attributes or {}).items()}

    def _value(self, key: str, value: Any) -> Any:
        # OTel attribute values are scalars or sequences of scalars; keep them that shape.
        cleaned = self._redactor.redact_attribute(key, value)
        return tuple(cleaned) if isinstance(cleaned, list) else cleaned

    def _redact_span(self, span: ReadableSpan) -> ReadableSpan:
        status = span.status
        if status.description:
            status = Status(status.status_code, self._redactor.redact_text(status.description))
        return ReadableSpan(
            name=self._redactor.redact_text(span.name),
            context=span.context,
            parent=span.parent,
            resource=span.resource,
            attributes=self._attrs(span.attributes),
            events=[
                Event(e.name, self._attrs(e.attributes), timestamp=e.timestamp) for e in span.events
            ],
            links=[Link(link.context, self._attrs(link.attributes)) for link in span.links],
            kind=span.kind,
            status=status,
            start_time=span.start_time,
            end_time=span.end_time,
            instrumentation_scope=span.instrumentation_scope,
        )


def build_tracer_provider(
    *,
    service_name: str,
    project: str,
    exporter: SpanExporter | None,
    batch: bool = True,
) -> TracerProvider:
    """A tracer provider whose spans reach ``exporter`` only through the redactor.

    With no exporter, spans are made and dropped, which keeps tests and local runs offline.
    """
    provider = TracerProvider(
        resource=Resource.create(
            {"service.name": service_name, "openinference.project.name": project}
        )
    )
    provider.add_span_processor(OpenInferenceSpanProcessor())
    if exporter is not None:
        redacting = RedactingSpanExporter(exporter)
        processor = BatchSpanProcessor(redacting) if batch else SimpleSpanProcessor(redacting)
        provider.add_span_processor(processor)
    return provider


def setup_tracing(
    *, service_name: str, project: str, phoenix_url: str | None, api_key: str | None
) -> TracerProvider:
    """Build the process's tracer provider, send it to Phoenix if configured, make it global."""
    exporter = None
    if phoenix_url:
        headers = {"authorization": f"Bearer {api_key}"} if api_key else {}
        exporter = OTLPSpanExporter(
            endpoint=f"{phoenix_url.rstrip('/')}/v1/traces", headers=headers
        )
    provider = build_tracer_provider(service_name=service_name, project=project, exporter=exporter)
    trace.set_tracer_provider(provider)
    return provider


def instrumentation(provider: TracerProvider) -> Instrumentation:
    """The Pydantic AI capability that traces a run into ``provider``. Content is kept: D13
    masks only secrets, and prompts and outputs stay for debugging and evals."""
    return Instrumentation(InstrumentationSettings(tracer_provider=provider, include_content=True))
