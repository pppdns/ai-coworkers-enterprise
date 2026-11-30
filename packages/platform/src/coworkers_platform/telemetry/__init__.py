"""JSON logs and OpenTelemetry tracing, with secrets masked before anything is exported (D13)."""

from coworkers_platform.telemetry.logs import JsonFormatter, setup_logging
from coworkers_platform.telemetry.redaction import Redactor, get_redactor, register_secrets
from coworkers_platform.telemetry.tracing import (
    RedactingSpanExporter,
    build_tracer_provider,
    instrumentation,
    setup_tracing,
)

__all__ = [
    "JsonFormatter",
    "RedactingSpanExporter",
    "Redactor",
    "build_tracer_provider",
    "get_redactor",
    "instrumentation",
    "register_secrets",
    "setup_logging",
    "setup_tracing",
]
