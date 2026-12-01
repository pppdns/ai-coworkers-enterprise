"""Runs in one process: duplicate events, run limits across a pause, giving up after the
attempts, and the cap on jobs a worker runs at once (M15, M17, M14, M18)."""

import asyncio
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fakes.redmine import FakeRedmine
from fakes.runtime import (
    CATALOG,
    LEAKED_SECRET,
    OUTSIDER,
    TEAM,
    Harness,
    approval,
    message,
    pending_call_id,
    team_file,
    write_spec,
)
from psycopg_pool import AsyncConnectionPool

from coworkers_platform import jobs
from coworkers_platform.audit import for_run
from coworkers_platform.chat import FakeChat
from coworkers_platform.identity import DirectoryError, TeamFileDirectory
from coworkers_platform.runs import IntakeError, execute, load_run, run_worker, submit
from coworkers_platform.telemetry import register_secrets

pytestmark = pytest.mark.db


async def _single_run(pool: AsyncConnectionPool) -> uuid.UUID:
    async with pool.connection() as conn:
        cur = await conn.execute("SELECT id FROM runs")
        [row] = await cur.fetchall()
    return row[0]


async def _state(pool: AsyncConnectionPool, run_id: uuid.UUID) -> tuple[Any, list[str]]:
    async with pool.connection() as conn:
        run = await load_run(conn, run_id)
        kinds = [e.kind for e in await for_run(conn, run_id)]
    return run, kinds


async def test_a_duplicate_event_starts_nothing(db_url: str, tmp_path: Path) -> None:
    write_spec(tmp_path)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        assert (
            await submit(pool, message(key="p1"), config_dir=tmp_path, catalog=CATALOG) == "started"
        )
        assert (
            await submit(pool, message(key="p1"), config_dir=tmp_path, catalog=CATALOG)
            == "duplicate"
        )
        async with pool.connection() as conn:
            cur = await conn.execute(
                "SELECT (SELECT count(*) FROM events), (SELECT count(*) FROM runs),"
                " (SELECT count(*) FROM jobs)"
            )
            assert await cur.fetchone() == (1, 1, 1)


async def test_an_agent_whose_needed_connector_is_off_starts_no_run(
    db_url: str, tmp_path: Path
) -> None:
    """D32: the test agent needs a tickets connector; with Redmine off it's off, with why."""
    write_spec(tmp_path)
    no_redmine = replace(CATALOG, enabled=CATALOG.enabled - {"redmine"})
    async with AsyncConnectionPool(db_url, open=False) as pool:
        with pytest.raises(IntakeError, match="is off: it needs a tickets connector"):
            await submit(pool, message(), config_dir=tmp_path, catalog=no_redmine)
        async with pool.connection() as conn:
            cur = await conn.execute(
                "SELECT (SELECT count(*) FROM runs), (SELECT count(*) FROM jobs)"
            )
            assert await cur.fetchone() == (0, 0)


async def test_a_run_records_the_requesters_own_team(db_url: str, tmp_path: Path) -> None:
    """A run's team is the agent's owner; ``requester_team`` is the requester's (M44)."""
    write_spec(tmp_path)
    teams = {
        "config_dir": tmp_path,
        "catalog": CATALOG,
        "directory": TeamFileDirectory(team_file(tmp_path)),
    }
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(key="p1"), **teams)
        await submit(pool, message(key="p2", by=OUTSIDER), **teams)
        await submit(pool, message(key="p3", by="no.team"), **teams)
        async with pool.connection() as conn:
            cur = await conn.execute("SELECT team, requester_team FROM runs ORDER BY created_at")
            assert await cur.fetchall() == [(TEAM, TEAM), (TEAM, "sales-na"), (TEAM, None)]


class Groups:
    """A directory like Redmine's groups: the requester is in the agent's team and another,
    or, ``down``, can't be asked."""

    def __init__(self, *, down: bool) -> None:
        self.down = down

    async def teams_of(self, login: str) -> frozenset[str]:
        if self.down:
            raise DirectoryError("Redmine didn't answer")
        return frozenset({TEAM, "sales-na"})

    async def aclose(self) -> None:
        pass


@pytest.mark.parametrize(("down", "member"), [(False, True), (True, False)])
async def test_membership_comes_from_the_directory_and_fails_closed(
    db_url: str, tmp_path: Path, down: bool, member: bool
) -> None:
    """D33: the team policy lets only members file tickets. A directory that can't be read
    makes the requester no member for the job, so the write is denied, not allowed."""
    write_spec(tmp_path)
    directory = Groups(down=down)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(), config_dir=tmp_path, catalog=CATALOG, directory=directory)
        h = Harness(pool, tmp_path, "file", directory=directory)
        await h.drain()
        run_id = await _single_run(pool)
        async with pool.connection() as conn:
            entries = await for_run(conn, run_id)
            cur = await conn.execute("SELECT requester_team FROM runs")
            assert await cur.fetchone() == (None,)  # two teams or unknown: none recorded
        create = [
            e.body
            for e in entries
            if e.kind == "policy_decision" and e.tool == "redmine.create_issue"
        ]
        assert [(d["member"], d["effect"]) for d in create] == [
            (member, "allow" if member else "deny")
        ]
        assert ("create_issue" in [c["tool"] for c in h.fake.calls]) is member


@pytest.mark.parametrize(
    ("plan", "limits", "reason", "slow"),
    [
        ("loop", {"steps": 4}, "run limit reached", 0.0),
        ("slow", {"seconds": 1}, "time limit", 5.0),
    ],
)
async def test_a_run_stops_at_its_limits(
    db_url: str, tmp_path: Path, plan: str, limits: dict, reason: str, slow: float
) -> None:
    write_spec(tmp_path, limits)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(), config_dir=tmp_path, catalog=CATALOG)
        h = Harness(pool, tmp_path, plan, fake=FakeRedmine(slow_seconds=slow))
        await h.drain()
        run, kinds = await _state(pool, await _single_run(pool))
        assert run.status == "failed"
        assert reason in run.error["reason"]
        assert kinds[-1] == "run_failed"
        assert [p[0] for p in h.chat.posts] == ["failure"]
        if plan == "loop":
            assert kinds.count("model_call") == 4


@pytest.mark.parametrize(
    ("audience", "private"), [("public", False), ("restricted", True), (None, True)]
)
@pytest.mark.parametrize(("plan", "post"), [("read", "reply"), ("approval", "approval_request")])
async def test_an_answer_from_a_restricted_source_is_flagged_restricted(
    db_url: str, tmp_path: Path, audience: str | None, private: bool, plan: str, post: str
) -> None:
    # The restricted flag (S22) for answers and approval cards: an unmarked result counts as
    # restricted.
    write_spec(tmp_path)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(), config_dir=tmp_path, catalog=CATALOG)
        h = Harness(pool, tmp_path, plan, fake=FakeRedmine(audience=audience))
        await h.drain()
        run_id = await _single_run(pool)
        assert [p[0] for p in h.chat.posts] == [post]
        assert (run_id in h.chat.private) is private


async def test_a_refusal_fails_the_run_at_once_without_retries(db_url: str, tmp_path: Path) -> None:
    write_spec(tmp_path)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(), config_dir=tmp_path, catalog=CATALOG)
        h = Harness(pool, tmp_path, "refuse")
        assert await h.drain(skip_backoff=True) == 1  # asking again would only repeat it
        run, _ = await _state(pool, await _single_run(pool))
        assert run.status == "failed"
        assert [(p[0], p[2]) for p in h.chat.posts] == [
            ("failure", "the model declined to answer this request")
        ]


async def test_limits_cover_the_whole_run_across_a_pause(db_url: str, tmp_path: Path) -> None:
    # 3 of the 4 allowed model requests are used before the pause. Counted from zero again,
    # the rest of the plan (3 more requests) would fit; carried over, the 5th is refused.
    write_spec(tmp_path, {"steps": 4})
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(), config_dir=tmp_path, catalog=CATALOG)
        h = Harness(pool, tmp_path, "carry")  # close_issue asks: it's a hard write
        await h.drain()
        run_id = await _single_run(pool)
        run, kinds = await _state(pool, run_id)
        assert run.status == "waiting"
        assert kinds.count("model_call") == 3
        assert [p[0] for p in h.chat.posts] == ["approval_request"]

        call_id = pending_call_id(run.conversation)
        await submit(pool, approval(run_id, call_id), config_dir=tmp_path, catalog=CATALOG)
        await h.drain()
        run, kinds = await _state(pool, run_id)
        assert run.status == "failed"
        assert "run limit reached" in run.error["reason"]
        assert kinds.count("model_call") == 4


async def test_a_job_that_keeps_failing_fails_its_run(db_url: str, tmp_path: Path) -> None:
    write_spec(tmp_path)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(), config_dir=tmp_path, catalog=CATALOG)
        h = Harness(pool, tmp_path, "broken", max_attempts=2)
        assert await h.drain(skip_backoff=True) == 2
        run, kinds = await _state(pool, await _single_run(pool))
        assert run.status == "failed"
        assert "gave up after 2 attempts" in run.error["reason"]
        assert "provider down" in run.error["reason"]
        assert kinds[-1] == "run_failed"
        assert [p[0] for p in h.chat.posts] == ["failure"]


async def test_a_secret_in_an_error_reaches_no_record_or_post(db_url: str, tmp_path: Path) -> None:
    register_secrets([(LEAKED_SECRET, "api_key")])
    write_spec(tmp_path)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(), config_dir=tmp_path, catalog=CATALOG)
        h = Harness(pool, tmp_path, "leaky", max_attempts=2)
        await h.drain(skip_backoff=True)
        run_id = await _single_run(pool)
        async with pool.connection() as conn:
            cur = await conn.execute(
                "SELECT (SELECT error::text FROM runs), (SELECT string_agg(last_error, ' ') FROM jobs),"
                " (SELECT string_agg(body::text, ' ') FROM audit_log)"
            )
            stored = await cur.fetchone()
        run, _ = await _state(pool, run_id)
        assert run.status == "failed"
        everything = " ".join(map(str, [*(stored or ()), h.chat.posts]))
        assert "provider refused token" in everything
        assert LEAKED_SECRET not in everything
        assert "[REDACTED:api_key" in everything


class FlakyChat(FakeChat):
    """Its first reply fails, like Mattermost being down for a moment."""

    async def post_reply(
        self, reply_to: Any, run_id: uuid.UUID, text: str, *, private: bool
    ) -> None:
        if not any(kind == "reply_failed" for kind, _, _ in self.posts):
            self.posts.append(("reply_failed", run_id, text))
            raise ConnectionError("chat down")
        await super().post_reply(reply_to, run_id, text, private=private)


async def test_a_failed_post_is_retried_without_rerunning_the_run(
    db_url: str, tmp_path: Path
) -> None:
    write_spec(tmp_path)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(), config_dir=tmp_path, catalog=CATALOG)
        h = Harness(pool, tmp_path, "file", chat=FlakyChat())
        assert await h.drain(skip_backoff=True) == 2
        run, kinds = await _state(pool, await _single_run(pool))
        assert run.status == "done"
        assert kinds.count("model_call") == 3  # the second attempt only posted
        assert [p[0] for p in h.chat.posts] == ["reply_failed", "reply"]


async def test_a_worker_that_lost_its_lease_leaves_the_run_alone(
    db_url: str, tmp_path: Path
) -> None:
    write_spec(tmp_path)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(), config_dir=tmp_path, catalog=CATALOG)
        async with pool.connection() as conn:
            stale = await jobs.claim(conn, "stalled", 0.1)
        await asyncio.sleep(0.2)  # one transaction per claim: now() doesn't move inside one
        async with pool.connection() as conn:
            assert await jobs.claim(conn, "new-owner", 30)  # takes the job over
        assert stale is not None
        h = Harness(pool, tmp_path, "file")
        await execute(h.runtime(), stale, "stalled")
        run, kinds = await _state(pool, stale.run_id)
        assert run.status == "running"  # not settled by the stalled worker
        assert "run_finished" not in kinds
        assert h.chat.posts == []


async def test_a_worker_runs_at_most_its_cap_at_once(db_url: str, tmp_path: Path) -> None:
    write_spec(tmp_path)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        for key in ("a", "b", "c"):
            await submit(pool, message(key=key), config_dir=tmp_path, catalog=CATALOG)
        fake = FakeRedmine(slow_seconds=0.5)
        h = Harness(pool, tmp_path, "slow", fake=fake)
        stop = asyncio.Event()

        async def stop_when_done() -> None:
            while True:
                async with pool.connection() as conn:
                    cur = await conn.execute("SELECT count(*) FROM runs WHERE status = 'done'")
                    row = await cur.fetchone()
                if row and row[0] == 3:
                    stop.set()
                    return
                await asyncio.sleep(0.1)

        watcher = asyncio.create_task(stop_when_done())
        await asyncio.wait_for(
            run_worker(
                h.runtime(),
                database_url=db_url,
                concurrency=2,
                lease_seconds=30,
                poll_seconds=0.2,
                stop=stop,
            ),
            timeout=30,
        )
        await watcher
        assert fake.max_active == 2
