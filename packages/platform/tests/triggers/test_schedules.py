"""Schedules (F41): which slot is due at a given time, the schedule file's checks, and a slot
that runs once however many workers tick it."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from fakes.runtime import AGENT, CATALOG, TEAM, write_spec
from psycopg_pool import AsyncConnectionPool

from coworkers_platform.chat import FakeChat
from coworkers_platform.management import load_spec
from coworkers_platform.triggers import Schedule, ScheduleError, Scheduler, due, load

WEEKDAYS_9 = Schedule(
    name="digest",
    team=TEAM,
    agent=AGENT,
    cron="0 9 * * 1-5",
    timezone="Europe/Berlin",
    channel="team",
    prompt="Post the digest.",
)
HOUR = timedelta(hours=1)


@pytest.mark.parametrize(
    ("now", "slot"),
    [
        ("2026-12-01T09:00:00+01:00", "2026-12-01T09:00:00+01:00"),  # a Tuesday, at the slot
        ("2026-12-01T08:30:00+00:00", "2026-12-01T09:00:00+01:00"),  # 09:30 in the schedule's zone
        ("2026-12-01T10:00:00+01:00", "2026-12-01T09:00:00+01:00"),  # late, within the grace
        ("2026-12-01T10:00:01+01:00", None),  # later: skipped, not caught up
        ("2026-12-01T08:59:59+01:00", None),  # before it: Monday's is long past
        ("2026-12-05T09:30:00+01:00", None),  # a Saturday: no slot that day
        ("2026-03-30T09:30:00+02:00", "2026-03-30T09:00:00+02:00"),  # summer time began Sunday
    ],
)
def test_the_slot_due_at_a_time(now: str, slot: str | None) -> None:
    found = due(WEEKDAYS_9, datetime.fromisoformat(now), HOUR)
    assert (found.isoformat() if found else None) == slot


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"cron": "0 9 * *"}, "five fields"),
        ({"cron": "0 25 * * *"}, "cron"),
        ({"timezone": "Europe/Atlantis"}, "unknown time zone"),
        ({"name": "Digest"}, "name"),
    ],
)
def test_a_bad_schedule_doesnt_load(tmp_path: Path, change: dict[str, Any], error: str) -> None:
    path = tmp_path / "schedules.yaml"
    entry = WEEKDAYS_9.model_dump() | change
    path.write_text(yaml.safe_dump({"version": 1, "schedules": [entry]}))
    with pytest.raises(ScheduleError, match=error):
        load(path)


class FlakyChat(FakeChat):
    """Can't find the channel on its first lookup, as a chat tool that's down."""

    def __init__(self) -> None:
        super().__init__()
        self.lookups = 0

    async def channel(self, bot: str, name: str) -> dict[str, Any] | None:
        self.lookups += 1
        if self.lookups == 1:
            raise ConnectionError("chat down")
        return await super().channel(bot, name)


async def _counts(pool: AsyncConnectionPool) -> tuple[int, int, int]:
    async with pool.connection() as conn:
        cur = await conn.execute(
            "SELECT (SELECT count(*) FROM events), (SELECT count(*) FROM runs),"
            " (SELECT count(*) FROM jobs)"
        )
        row = await cur.fetchone()
    assert row is not None
    return row


@pytest.mark.db
async def test_a_slot_runs_once_however_many_workers_tick(db_url: str, tmp_path: Path) -> None:
    write_spec(tmp_path)
    now = datetime.fromisoformat("2026-12-01T09:00:30+01:00")
    async with AsyncConnectionPool(db_url, open=False) as pool:
        workers = [
            Scheduler(pool, [WEEKDAYS_9], FakeChat(), tmp_path, CATALOG, HOUR) for _ in range(2)
        ]
        ticks = await asyncio.gather(*(w.tick(now) for w in workers))
        assert sorted(t["digest"] for t in ticks) == ["duplicate", "started"]
        assert [await w.tick(now + timedelta(minutes=5)) for w in workers] == [{}, {}]
        assert await _counts(pool) == (1, 1, 1)


@pytest.mark.db
async def test_a_slot_that_fails_is_tried_again_unless_its_config_is_wrong(
    db_url: str, tmp_path: Path
) -> None:
    write_spec(tmp_path)
    now = datetime.fromisoformat("2026-12-01T09:00:30+01:00")
    no_agent = WEEKDAYS_9.model_copy(update={"name": "gone", "agent": "no-such-agent"})
    async with AsyncConnectionPool(db_url, open=False) as pool:
        chat = FlakyChat()
        worker = Scheduler(pool, [WEEKDAYS_9, no_agent], chat, tmp_path, CATALOG, HOUR)
        assert await worker.tick(now) == {}  # chat down; the missing agent is skipped
        assert await worker.tick(now) == {"digest": "started"}  # tried again
        assert await worker.tick(now) == {}
        assert chat.lookups == 2
        assert await _counts(pool) == (1, 1, 1)


ROOT = Path(__file__).parents[4]


def test_the_dev_schedules_name_agents_that_are_on_with_bots_that_have_accounts() -> None:
    """dev/schedules.yaml against agents/ and dev/platform.env: a renamed agent or bot, or one
    without BOT_GROUPS, would otherwise fail only when a slot fires."""
    env = dict(
        line.split("=", 1)
        for line in (ROOT / "dev" / "platform.env").read_text().splitlines()
        if line and not line.startswith("#")
    )
    with_accounts = set(json.loads(env["COWORKERS_REDMINE__BOT_GROUPS"]))
    for schedule in load(ROOT / "dev" / "schedules.yaml"):
        loaded = load_spec(ROOT / "agents", schedule.team, schedule.agent, CATALOG)
        assert loaded.off is None, schedule.name
        assert loaded.bot in with_accounts, schedule.name
