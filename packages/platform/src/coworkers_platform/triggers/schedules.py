"""Scheduled work (F41): the deployment's schedule file (``COWORKERS_SCHEDULE_FILE``) and the
worker's scheduler.

A schedule names an agent, a cron expression in a time zone, the chat channel its answer goes
to and the request. Each slot is one event (``events.scheduled``): a message nobody sent, so the
run acts as the agent's bot (D40), and its answer is a new post in the channel. The event's
``dedup_key`` is the schedule and the slot, so every worker ticks and the slot still runs once
(M15). A slot later than the grace window, because no worker was up, is skipped, not caught up.

Time is the caller's: ``slot``, ``due`` and ``Scheduler.tick`` take ``now``, so tests and evals
fire a slot at the time they choose, and ``coworkers-platform schedules fire`` fires one by hand.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from cronsim import CronSim, CronSimError
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from coworkers_platform import events
from coworkers_platform.chat import ChatInterface
from coworkers_platform.management import Catalog, SpecError, load_spec
from coworkers_platform.runs import IntakeError, Outcome, submit

log = logging.getLogger(__name__)

NAME = r"^[a-z0-9][a-z0-9-]*$"


class ScheduleError(Exception):
    """A schedule that can't fire as configured: its file, its agent or its channel."""


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str = Field(pattern=NAME)
    team: str = Field(pattern=NAME)  # the agent's owning team
    agent: str = Field(pattern=NAME)
    cron: str  # five fields, minute first, in ``timezone``
    timezone: str = "UTC"
    channel: str = Field(min_length=1)  # the chat channel the answer goes to, by name
    prompt: str = Field(min_length=1)  # what the run is asked

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ValueError(f"unknown time zone {value!r}") from e
        return value

    @model_validator(mode="after")
    def _valid_cron(self) -> Self:
        if len(self.cron.split()) != 5:
            raise ValueError(f"cron {self.cron!r}: five fields, minute first")
        try:
            CronSim(self.cron, datetime.now(self.zone))
        except CronSimError as e:
            raise ValueError(f"cron {self.cron!r}: {e}") from e
        return self

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


class ScheduleFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal[1]
    schedules: list[Schedule] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_names(self) -> Self:
        names = [s.name for s in self.schedules]
        if twice := sorted({n for n in names if names.count(n) > 1}):
            raise ValueError(f"schedule names appear twice: {', '.join(twice)}")
        return self


def load(path: Path) -> list[Schedule]:
    try:
        return ScheduleFile.model_validate(yaml.safe_load(path.read_bytes())).schedules
    except (OSError, yaml.YAMLError, ValidationError) as e:
        raise ScheduleError(f"{path}: {e}") from e


def slot(schedule: Schedule, now: datetime) -> datetime | None:
    """The schedule's latest slot at or before ``now`` (aware), in its time zone."""
    after = now.astimezone(schedule.zone).replace(microsecond=0) + timedelta(seconds=1)
    try:
        return next(CronSim(schedule.cron, after, reverse=True))  # strictly before ``after``
    except StopIteration:  # none in the last 50 years
        return None


def due(schedule: Schedule, now: datetime, grace: timedelta) -> datetime | None:
    """The slot to fire at ``now``: the latest, unless it's more than ``grace`` ago."""
    latest = slot(schedule, now)
    return latest if latest is not None and now - latest <= grace else None


async def fire(
    pool: AsyncConnectionPool,
    schedule: Schedule,
    at: datetime,
    *,
    chat: ChatInterface,
    config_dir: Path,
    catalog: Catalog,
) -> Outcome:
    """Submit the slot ``at``'s event: ``started``, or ``duplicate`` when the slot already ran.
    ``ScheduleError`` when its agent or channel can't be used as configured."""
    try:
        loaded = load_spec(config_dir, schedule.team, schedule.agent, catalog)
        reply_to = await chat.channel(loaded.bot, schedule.channel)
    except (SpecError, LookupError) as e:
        raise ScheduleError(f"{schedule.name}: {e}") from e
    event = events.scheduled(
        schedule.name,
        at,
        schedule.prompt,
        agent=schedule.agent,
        team=schedule.team,
        reply_to=reply_to,
    )
    try:
        return await submit(pool, event, config_dir=config_dir, catalog=catalog)
    except IntakeError as e:  # the agent is off with these connectors (D32)
        raise ScheduleError(f"{schedule.name}: {e}") from e


@dataclass
class Scheduler:
    pool: AsyncConnectionPool
    schedules: Sequence[Schedule]
    chat: ChatInterface
    config_dir: Path
    catalog: Catalog
    grace: timedelta = timedelta(hours=1)
    # The last slot this process settled per schedule, so a tick doesn't submit it again.
    _settled: dict[str, datetime] = field(default_factory=dict)

    async def tick(self, now: datetime) -> dict[str, Outcome]:
        """Fire each schedule's due slot not settled yet. A slot that fails as configured is
        logged once and settled; any other failure, such as chat not answering, is tried again
        on the next tick."""
        out: dict[str, Outcome] = {}
        for schedule in self.schedules:
            at = due(schedule, now, self.grace)
            if at is None or self._settled.get(schedule.name) == at:
                continue
            where = {"schedule": schedule.name, "slot": at.isoformat()}
            try:
                out[schedule.name] = await fire(
                    self.pool,
                    schedule,
                    at,
                    chat=self.chat,
                    config_dir=self.config_dir,
                    catalog=self.catalog,
                )
            except ScheduleError as e:
                log.warning(
                    "a schedule can't fire; skipping its slot", extra=where | {"error": str(e)}
                )
            except Exception:
                log.exception("couldn't fire a schedule; trying again", extra=where)
                continue
            else:
                log.info("schedule fired", extra=where | {"outcome": out[schedule.name]})
            self._settled[schedule.name] = at
        return out


async def run(
    scheduler: Scheduler,
    stop: asyncio.Event,
    *,
    every: float = 30.0,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> None:
    """Tick every ``every`` seconds until ``stop``; an error never stops the worker."""
    log.info("scheduler started", extra={"schedules": [s.name for s in scheduler.schedules]})
    while not stop.is_set():
        try:
            await scheduler.tick(clock())
        except Exception:
            log.exception("the scheduler's tick failed")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=every)
