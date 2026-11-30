"""The ``coworkers-platform`` command: one image, one role per process (S1).

Roles: ``api``, ``worker``, ``bootstrap`` (one-shot first-start setup), ``migrate``,
``trace-check``, which sends one span through the real pipeline to check tracing, and
``runs show``, which prints a run from the audit log as one reader may see it (M39, M13).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import uuid
from pathlib import Path

from coworkers_platform.settings import Settings, load_settings
from coworkers_platform.telemetry import (
    get_redactor,
    register_secrets,
    setup_logging,
    setup_tracing,
)

log = logging.getLogger("coworkers_platform")


def _start(settings: Settings, role: str, *, tracing: bool) -> None:
    """Logging first, then secrets into the redactor, then tracing: nothing unmasked leaks."""
    setup_logging(settings.log_level)
    if settings.redaction_key is not None:
        get_redactor().set_key(settings.redaction_key.get_secret_value().encode())
    register_secrets(settings.secret_values())
    if tracing:
        api_key = settings.phoenix_api_key.get_secret_value() if settings.phoenix_api_key else None
        setup_tracing(
            service_name=f"coworkers-platform-{role}",
            project=settings.phoenix_project,
            phoenix_url=settings.phoenix_url,
            api_key=api_key,
        )


class _SkipHealthChecks(logging.Filter):
    """Drops uvicorn's access line for health checks, which Compose makes every 5 seconds."""

    def __init__(self, path: str) -> None:
        super().__init__()
        self._path = path

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args if isinstance(record.args, tuple) else ()
        return not (len(args) > 2 and args[2] == self._path)


def _api(settings: Settings) -> None:
    import uvicorn

    from coworkers_platform.api import HEALTH_PATH, create_app

    logging.getLogger("uvicorn.access").addFilter(_SkipHealthChecks(HEALTH_PATH))

    uvicorn.run(
        create_app(settings),
        host=settings.api_host,
        port=settings.api_port,
        log_config=None,  # keep our JSON handler
        proxy_headers=False,
    )


def _migrate(settings: Settings, directory: Path | None) -> None:
    from coworkers_platform.db import migrate
    from coworkers_platform.db.migrations import MIGRATIONS_DIR

    applied = asyncio.run(
        migrate(settings.database_url.get_secret_value(), directory or MIGRATIONS_DIR)
    )
    log.info("migrations applied", extra={"applied": applied})


def _bootstrap(settings: Settings) -> None:
    from coworkers_platform import bootstrap

    asyncio.run(bootstrap.run(settings))


def _worker(settings: Settings) -> None:
    from coworkers_platform.cli import worker

    asyncio.run(worker.main(settings))


def _runs_show(settings: Settings, run_id: uuid.UUID, reader: str) -> int:
    from coworkers_platform.cli import runs

    return asyncio.run(runs.show(settings, run_id, reader))


def _trace_check(settings: Settings, text: str) -> None:
    from opentelemetry import trace

    with trace.get_tracer("coworkers_platform.cli").start_as_current_span("trace-check") as span:
        span.set_attribute("check.text", text)
        trace_id = format(span.get_span_context().trace_id, "032x")
    provider = trace.get_tracer_provider()
    flush = getattr(provider, "force_flush", None)
    if flush is not None:
        flush()
    log.info("trace-check span sent", extra={"trace_id_sent": trace_id})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="coworkers-platform", description=__doc__)
    sub = parser.add_subparsers(dest="role", required=True)
    sub.add_parser("api", help="serve the HTTP API")
    sub.add_parser("worker", help="run jobs from the queue")
    sub.add_parser("bootstrap", help="first-start setup: migrations, Phoenix API key")
    m = sub.add_parser("migrate", help="apply pending database migrations")
    m.add_argument("--dir", type=Path, help="migrations folder (default: the package's)")
    t = sub.add_parser("trace-check", help="send one span with the given text to Phoenix")
    t.add_argument("text")
    r = sub.add_parser("runs", help="inspect runs from the audit log (M39)")
    r_sub = r.add_subparsers(dest="action", required=True)
    rs = r_sub.add_parser("show", help="a run's steps, decisions, approvals and errors")
    rs.add_argument("run_id", type=uuid.UUID)
    rs.add_argument(
        "--as", dest="reader", required=True, help="the login reading it: its requester or an admin"
    )
    args = parser.parse_args(argv)

    # The take-home's prefix, renamed in R2 (D36): settings would ignore it without a word, or
    # fail on a missing value it was meant to set. Before settings load, so it's seen either
    # way; spelled in two parts so scripts/rename-project leaves it alone.
    old = "FOO" + "_"
    if stale := sorted(name for name in os.environ if name.startswith(old)):
        print(f"ignoring variables with the old prefix {old}: {', '.join(stale)}", file=sys.stderr)  # noqa: T201
    settings = load_settings()
    if args.role == "runs":
        settings.log_level = "WARNING"  # stdout is for the run, not for info logs
    _start(settings, args.role, tracing=args.role in ("api", "worker", "trace-check"))
    try:
        match args.role:
            case "api":
                _api(settings)
            case "worker":
                _worker(settings)
            case "bootstrap":
                _bootstrap(settings)
            case "migrate":
                _migrate(settings, args.dir)
            case "trace-check":
                _trace_check(settings, args.text)
            case "runs":
                return _runs_show(settings, args.run_id, args.reader)
    except Exception:
        log.exception("role failed", extra={"role": args.role})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
