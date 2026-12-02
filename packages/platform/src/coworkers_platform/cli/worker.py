"""The worker role: runs jobs from the queue through ``runs`` (M14, M18).

Model calls go through the model gateway on the configured route (D20); without a key, a run
fails saying what to set. Runs reach people through the chat connector's interface, as each
agent's bot (R10); without a chat connector enabled, posts go to the logging fake chat. The
enabled connectors' MCP servers and the bot tokens are read from the secrets store at start (R4).
With a schedule file, and unless ``COWORKERS_SCHEDULES_ENABLED`` is false, it also fires the
schedules' due slots (F41); a file that doesn't load is logged, and the worker runs on without.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from datetime import timedelta

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider

from coworkers_platform import connectors, triggers
from coworkers_platform.agents import RunLimits
from coworkers_platform.chat import ChatInterface, FakeChat
from coworkers_platform.db import create_pool
from coworkers_platform.management import Catalog, SpecError, list_specs
from coworkers_platform.model_gateway import ModelGateway
from coworkers_platform.runs import Runtime, run_worker
from coworkers_platform.secrets import SecretsError, SecretsStore
from coworkers_platform.settings import Settings
from coworkers_platform.telemetry import instrumentation
from coworkers_platform.tool_gateway import ToolGateway

log = logging.getLogger(__name__)


def limits(settings: Settings) -> RunLimits:
    return RunLimits(
        steps=settings.run_max_steps,
        tokens=settings.run_max_tokens,
        cost_usd=settings.run_max_cost_usd,
        seconds=settings.run_max_seconds,
    )


def log_agents(settings: Settings, catalog: Catalog) -> None:
    """One line per agent that's off and why, so a missing connector is seen at start."""
    try:
        specs = list_specs(settings.config_dir, catalog)
    except SpecError:
        log.exception("the agent specs don't load")
        return
    for loaded in specs:
        if loaded.off is not None:
            log.warning(
                "agent off: it " + loaded.off,
                extra={"agent": f"{loaded.team}/{loaded.agent}"},
            )


async def main(settings: Settings, enabled: connectors.Enabled) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    database_url = settings.database_url.get_secret_value()
    pool = create_pool(database_url, max_size=settings.worker_concurrency * 2 + 2)
    await pool.open(wait=False)
    credentials: dict[str, str] = {}
    writers: dict[str, dict[str, tuple[str, str]]] = {}  # bots' own credentials (R15c)
    chat: ChatInterface = FakeChat()
    if settings.secrets_key is None:
        log.warning("no secrets key; running without MCP servers or a chat connector")
    else:
        try:
            async with pool.connection() as conn:
                store = SecretsStore(settings.secrets_key.get_secret_value())
                credentials = await connectors.ready(conn, store, enabled)
                writers = await connectors.bot_credentials(conn, store, enabled)
                setup = connectors.Setup(settings, connectors.catalog(credentials))
                chat = await connectors.load_chat(conn, store, enabled, setup) or chat
        except SecretsError:
            log.exception("the secrets store can't be read; running without MCP servers")
    # Runs resolve against the connectors whose servers were built (`connectors.ready`, as the
    # api does): one enabled but without its credential is off, so an agent that only uses it
    # optionally still runs, and one that needs it gets no run from the api.
    catalog = connectors.catalog(credentials)
    accounts = connectors.accounts(enabled, credentials, made=connectors.made_bots(pool))
    log_agents(settings, catalog)
    provider = trace.get_tracer_provider()
    outer = [instrumentation(provider)] if isinstance(provider, TracerProvider) else []
    rt = Runtime(
        pool=pool,
        config_dir=settings.config_dir,
        catalog=catalog,
        models=ModelGateway.for_route(settings.models, settings.llm_route, settings.llm_api_key()),
        tools=ToolGateway(connectors.build_servers(enabled, credentials, writers), accounts),
        chat=chat,
        limits=limits(settings),
        max_attempts=settings.job_max_attempts,
        outer=outer,
        lease_seconds=settings.job_lease_seconds,
        directory=connectors.directory(
            settings.directory, enabled, credentials, accounts, settings.team_file
        ),
    )
    schedules: list[triggers.Schedule] = []
    if settings.schedule_file is not None and settings.schedules_enabled:
        try:
            schedules = triggers.load(settings.schedule_file)
        except triggers.ScheduleError:
            log.exception("the schedule file doesn't load; no schedules fire")
    scheduler = (
        asyncio.create_task(
            triggers.run(
                triggers.Scheduler(
                    pool,
                    schedules,
                    chat,
                    settings.config_dir,
                    catalog,
                    grace=timedelta(minutes=settings.schedule_grace_minutes),
                ),
                stop,
            )
        )
        if schedules
        else None
    )
    try:
        await run_worker(
            rt,
            database_url=database_url,
            concurrency=settings.worker_concurrency,
            lease_seconds=settings.job_lease_seconds,
            poll_seconds=min(settings.job_poll_seconds, settings.worker_heartbeat_seconds),
            stop=stop,
            heartbeat_file=settings.worker_heartbeat_file,
        )
    finally:
        if scheduler is not None:
            stop.set()
            await asyncio.gather(scheduler, return_exceptions=True)
        await chat.aclose()
        await pool.close()
