"""Crash and resume, and waits that end in another process (M38, M14, D23).

Each worker is a real process (``worker_proc.py``). A crash is ``os._exit`` at a chosen point;
the next process takes the job over when its lease runs out. The fake Redmine logs every call
to a file, so "the write was made once" is counted in the system, not in our own records.
"""

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fakes.redmine import logged_calls
from fakes.runtime import CATALOG, approval, count, message, pending_call_id, write_spec
from psycopg_pool import AsyncConnectionPool

from coworkers_platform.audit import for_run
from coworkers_platform.runs import deliver_result, load_run, submit

pytestmark = pytest.mark.db

TESTS = Path(__file__).parents[1]
PROC = Path(__file__).with_name("worker_proc.py")


def worker(db_url: str, config: Path, work: Path, plan: str, crash: str | None = None) -> int:
    args = [sys.executable, str(PROC), db_url, str(config), str(work), plan]
    env = os.environ | {"PYTHONPATH": str(TESTS), "PYDANTIC_AI_NO_BANNER": "1"}
    done = subprocess.run(  # noqa: S603 - our own helper, with our own arguments
        args + ([crash] if crash else []),
        check=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if done.returncode not in (0, 9):
        raise AssertionError(f"worker exited {done.returncode}:\n{done.stderr[-3000:]}")
    return done.returncode


async def _start(pool: AsyncConnectionPool, config: Path) -> uuid.UUID:
    assert await submit(pool, message(), config_dir=config, catalog=CATALOG) == "started"
    async with pool.connection() as conn:
        cur = await conn.execute("SELECT id FROM runs")
        row = await cur.fetchone()
    assert row is not None
    return row[0]


async def _run(pool: AsyncConnectionPool, run_id: uuid.UUID):
    async with pool.connection() as conn:
        run = await load_run(conn, run_id)
        entries = await for_run(conn, run_id)
    assert run is not None
    return run, [e.kind for e in entries]


def _tools(work: Path) -> list[str]:
    return [c["tool"] for c in logged_calls(work / "calls.jsonl")]


@pytest.mark.parametrize(
    ("crash", "model_calls_after_restart"),
    [
        # Killed after the write and its result were saved, before the last model call:
        # the restart makes only that model call and no tool call again.
        ("before_request:3", 1),
        # Killed after the write was made and audited, before the step was saved: the
        # restart runs that step's call again, and the repeat check returns the logged
        # result instead of making the write twice (M15). No model call repeats.
        ("after_write", 1),
    ],
)
async def test_a_crashed_run_resumes_without_repeating_finished_work(
    db_url: str, tmp_path: Path, crash: str, model_calls_after_restart: int
) -> None:
    config, work = tmp_path / "config", tmp_path / "work"
    work.mkdir()
    write_spec(config)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        run_id = await _start(pool, config)
        assert worker(db_url, config, work, "file", crash) == 9
        assert count(work / "model.log") == 2
        assert worker(db_url, config, work, "file") == 0

        run, kinds = await _run(pool, run_id)
        assert run.status == "done"
        assert count(work / "model.log") == 2 + model_calls_after_restart
        assert _tools(work) == ["search_issues", "create_issue"]  # each made once
        assert kinds.count("tool_call_repeated") == (1 if crash == "after_write" else 0)
        assert kinds[-1] == "run_finished"


@pytest.mark.parametrize("crash", [None, "before_approved_close"])
async def test_a_run_paused_for_approval_resumes_in_another_process(
    db_url: str, tmp_path: Path, crash: str | None
) -> None:
    config, work = tmp_path / "config", tmp_path / "work"
    work.mkdir()
    write_spec(config)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        run_id = await _start(pool, config)
        worker(db_url, config, work, "approval")
        run, kinds = await _run(pool, run_id)
        assert (run.status, kinds[-1]) == ("waiting", "approval_asked")
        assert _tools(work) == ["search_issues"]  # the close waits for the requester

        assert run.conversation is not None
        call_id = pending_call_id(run.conversation)
        # Only the requester approves (S13); someone else's answer changes nothing.
        refused = await submit(
            pool, approval(run_id, call_id, by="bob.li"), config_dir=config, catalog=CATALOG
        )
        assert refused == "refused"
        assert (
            await submit(pool, approval(run_id, call_id), config_dir=config, catalog=CATALOG)
            == "answered"
        )
        assert (
            await submit(pool, approval(run_id, call_id), config_dir=config, catalog=CATALOG)
            == "duplicate"
        )

        if crash:
            # Killed after the continuation's first save, before the approved call ran: the
            # answer must survive, or the restart would ask for the approval again.
            assert worker(db_url, config, work, "approval", crash) == 9
        worker(db_url, config, work, "approval")
        run, kinds = await _run(pool, run_id)
        assert run.status == "done"
        assert kinds.count("approval_asked") == 1
        assert _tools(work) == ["search_issues", "close_issue"]
        assert kinds.count("approval_answered") == 1


async def test_a_run_waiting_for_a_late_result_resumes_with_it(db_url: str, tmp_path: Path) -> None:
    config, work = tmp_path / "config", tmp_path / "work"
    work.mkdir()
    write_spec(config)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        run_id = await _start(pool, config)
        worker(db_url, config, work, "late")
        run, _ = await _run(pool, run_id)
        assert run.status == "waiting"
        assert run.conversation is not None
        call_id = pending_call_id(run.conversation)
        assert not await deliver_result(pool, run_id, "not-a-pending-call", {"id": 1})

        assert await deliver_result(pool, run_id, call_id, {"id": 777, "via": "handoff"})
        worker(db_url, config, work, "late")
        run, kinds = await _run(pool, run_id)
        assert run.status == "done"
        assert _tools(work) == []  # the deferred call's result came from outside
        assert "777" in str(run.conversation["messages"][-1])
        assert "tool_result_delivered" in kinds
