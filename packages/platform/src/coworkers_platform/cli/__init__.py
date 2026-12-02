"""The ``coworkers-platform`` command: one image, one role per process (S1).

Roles: ``api``, ``worker``, ``bootstrap`` (one-shot first-start setup), ``migrate``,
``trace-check``, which sends one span through the real pipeline to check tracing, ``runs
show``, which prints a run from the audit log as one reader may see it (M39, M13), and
``agents``, which lists the agents and whether each is on with the enabled connectors (R4), and
``whois``, which shows a person's account in each enabled tool (D38), and ``schedules list``
and ``schedules fire``, the deployment's schedules and one slot fired by hand (F41).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path

from coworkers_platform import connectors
from coworkers_platform.settings import Settings, load_settings
from coworkers_platform.telemetry import (
    get_redactor,
    register_secrets,
    setup_logging,
    setup_tracing,
)

log = logging.getLogger("coworkers_platform")
# The project's earlier names; scripts/rename-project adds each old one.
PAST_NAMES = ("FOO",)


def _start(settings: Settings, enabled: connectors.Enabled, role: str, *, tracing: bool) -> None:
    """Logging first, then secrets into the redactor, then tracing: nothing unmasked leaks."""
    setup_logging(settings.log_level)
    if settings.redaction_key is not None:
        get_redactor().set_key(settings.redaction_key.get_secret_value().encode())
    register_secrets(settings.secret_values())
    register_secrets(connectors.secret_values())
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


def _api(settings: Settings, enabled: connectors.Enabled) -> None:
    import uvicorn

    from coworkers_platform.api import HEALTH_PATH, create_app

    logging.getLogger("uvicorn.access").addFilter(_SkipHealthChecks(HEALTH_PATH))

    uvicorn.run(
        create_app(settings, enabled),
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


def _bootstrap(settings: Settings, enabled: connectors.Enabled) -> None:
    from coworkers_platform import bootstrap

    asyncio.run(bootstrap.run(settings, enabled))


def _worker(settings: Settings, enabled: connectors.Enabled) -> None:
    from coworkers_platform.cli import worker

    asyncio.run(worker.main(settings, enabled))


def _agents(settings: Settings, enabled: connectors.Enabled) -> int:
    """Each agent, on or off with the reason, and the connectors it uses. Reads the app's
    environment (which names a database it doesn't connect to) and ``agents/``; no tool is
    reached."""
    from coworkers_platform.management import SpecError, list_specs

    print(f"connectors enabled: {', '.join(sorted(enabled)) or 'none'}")  # noqa: T201
    try:
        specs = list_specs(settings.config_dir, connectors.catalog(enabled))
    except SpecError as e:
        print(f"the agent specs don't load: {e}", file=sys.stderr)  # noqa: T201
        return 1
    for loaded in specs:
        name = f"{loaded.team}/{loaded.agent}"
        if loaded.off is not None:
            print(f"off  {name}: it {loaded.off}")  # noqa: T201
        else:
            used = sorted({tool.split(".", 1)[0] for tool in loaded.tools})
            print(f"on   {name}: {', '.join(used) or 'no tools'}")  # noqa: T201
    return 0


def _runs_show(settings: Settings, run_id: uuid.UUID, reader: str) -> int:
    from coworkers_platform.cli import runs

    return asyncio.run(runs.show(settings, run_id, reader))


def _whois(settings: Settings, enabled: connectors.Enabled, login: str) -> int:
    from coworkers_platform.cli.whois import whois

    return asyncio.run(whois(settings, enabled, login))


def _schedules(settings: Settings, enabled: connectors.Enabled, args: argparse.Namespace) -> int:
    from coworkers_platform.cli import schedules

    if args.action == "list":
        return schedules.show(settings)
    return asyncio.run(schedules.fire(settings, enabled, args.name, args.at))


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
    sub.add_parser("agents", help="list the agents and whether each is on (R4)")
    w = sub.add_parser("whois", help="a person's account in each enabled tool (D38)")
    w.add_argument("login", help="their chat login")
    sc = sub.add_parser("schedules", help="the schedules, and firing one slot by hand (F41)")
    sc_sub = sc.add_subparsers(dest="action", required=True)
    sc_sub.add_parser("list", help="each schedule and its latest slot")
    sf = sc_sub.add_parser("fire", help="fire a schedule's latest slot, or the one at --at")
    sf.add_argument("name")
    sf.add_argument(
        "--at",
        type=datetime.fromisoformat,
        help="a time (ISO 8601); its slot fires, the latest at or before it",
    )
    args = parser.parse_args(argv)

    # The project's past names (D36): settings would ignore their variables without a word, or
    # fail on a missing value one was meant to set. Before settings load, so it's seen either
    # way. Bare names, which scripts/rename-project leaves alone and adds the old name to.
    for past in PAST_NAMES:
        old = past + "_"
        if stale := sorted(name for name in os.environ if name.upper().startswith(old)):
            print(  # noqa: T201
                f"ignoring variables with the old prefix {old}: {', '.join(stale)}", file=sys.stderr
            )
    # Before R4 a connector's settings had one underscore (COWORKERS_REDMINE_URL); they'd now be
    # ignored and leave the connector off without a word.
    # Settings read names in any case, so the check does too.
    names = "|".join(name.upper() for name in connectors.BY_NAME)
    pre_r4 = re.compile(rf"COWORKERS_({names})_[A-Z]", re.IGNORECASE)
    if old_style := sorted(n for n in os.environ if pre_r4.match(n)):
        print(  # noqa: T201
            f"ignoring connector settings named before R4: {', '.join(old_style)}; "
            "use COWORKERS_<NAME>__<FIELD>",
            file=sys.stderr,
        )
    settings = load_settings()
    try:
        enabled = connectors.load()
        connectors.check_directory(settings.directory, enabled)
    except connectors.ConnectorConfigError as e:
        print(f"connector settings: {e}", file=sys.stderr)  # noqa: T201
        return 2
    if args.role in ("runs", "agents", "whois", "schedules"):
        settings.log_level = "WARNING"  # stdout is for the output, not for info logs
    _start(settings, enabled, args.role, tracing=args.role in ("api", "worker", "trace-check"))
    try:
        match args.role:
            case "api":
                _api(settings, enabled)
            case "worker":
                _worker(settings, enabled)
            case "bootstrap":
                _bootstrap(settings, enabled)
            case "agents":
                return _agents(settings, enabled)
            case "migrate":
                _migrate(settings, args.dir)
            case "trace-check":
                _trace_check(settings, args.text)
            case "runs":
                return _runs_show(settings, args.run_id, args.reader)
            case "whois":
                return _whois(settings, enabled, args.login)
            case "schedules":
                return _schedules(settings, enabled, args)
    except Exception:
        log.exception("role failed", extra={"role": args.role})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
