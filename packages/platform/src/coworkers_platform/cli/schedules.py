"""``coworkers-platform schedules``: the deployment's schedules, and firing one slot by hand
(F41). A fired slot is the event the scheduler would submit: the worker runs it, its answer is
posted in the schedule's channel, and firing the same slot again does nothing (M15)."""

from __future__ import annotations

import sys
from datetime import UTC, datetime

from coworkers_platform import connectors, triggers
from coworkers_platform.db import create_pool
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings


def _schedules(settings: Settings) -> list[triggers.Schedule] | None:
    if settings.schedule_file is None:
        print("no schedule file: set COWORKERS_SCHEDULE_FILE", file=sys.stderr)  # noqa: T201
        return None
    try:
        return triggers.load(settings.schedule_file)
    except triggers.ScheduleError as e:
        print(f"the schedule file doesn't load: {e}", file=sys.stderr)  # noqa: T201
        return None


def show(settings: Settings) -> int:
    """Each schedule, with its latest slot and whether the worker fires it on its own."""
    schedules = _schedules(settings)
    if schedules is None:
        return 1
    ticking = "on" if settings.schedules_enabled else "off (COWORKERS_SCHEDULES_ENABLED)"
    print(f"the worker fires due slots: {ticking}")  # noqa: T201
    now = datetime.now(UTC)
    for s in schedules:
        latest = triggers.slot(s, now)
        print(  # noqa: T201
            f"{s.name}: {s.team}/{s.agent} at '{s.cron}' {s.timezone} in #{s.channel}; "
            f"latest slot {latest.isoformat() if latest else 'none'}"
        )
    return 0


async def fire(
    settings: Settings, enabled: connectors.Enabled, name: str, at: datetime | None
) -> int:
    """Fire the slot of schedule ``name`` at or before ``at`` (now by default), late or not."""
    schedules = _schedules(settings)
    if schedules is None:
        return 1
    found = {s.name: s for s in schedules}.get(name)
    if found is None:
        print(f"no schedule {name!r}; `schedules list` shows them", file=sys.stderr)  # noqa: T201
        return 1
    now = datetime.now(UTC)
    when = at or now
    if when.tzinfo is None:
        when = when.replace(tzinfo=found.zone)  # a time without a zone is the schedule's
    if when > now:  # firing it now would use up a slot still to come, which then wouldn't run
        print(f"{when.isoformat()} is in the future", file=sys.stderr)  # noqa: T201
        return 1
    slot = triggers.slot(found, when)
    if slot is None:
        print(f"{name} has no slot before {when.isoformat()}", file=sys.stderr)  # noqa: T201
        return 1
    if settings.secrets_key is None:
        print("COWORKERS_SECRETS_KEY is needed to post as the bot", file=sys.stderr)  # noqa: T201
        return 1
    pool = create_pool(settings.database_url.get_secret_value(), max_size=2)
    await pool.open()
    chat = None
    try:
        async with pool.connection() as conn:
            store = SecretsStore(settings.secrets_key.get_secret_value())
            credentials = await connectors.ready(conn, store, enabled)
            catalog = connectors.catalog(credentials)
            chat = await connectors.load_chat(
                conn, store, enabled, connectors.Setup(settings, catalog)
            )
        if chat is None:
            print("no chat connector is enabled to post in", file=sys.stderr)  # noqa: T201
            return 1
        outcome = await triggers.fire(
            pool, found, slot, chat=chat, config_dir=settings.config_dir, catalog=catalog
        )
    except triggers.ScheduleError as e:
        print(str(e), file=sys.stderr)  # noqa: T201
        return 1
    finally:
        if chat is not None:
            await chat.aclose()
        await pool.close()
    print(f"{name} at {slot.isoformat()}: {outcome}")  # noqa: T201
    return 0
