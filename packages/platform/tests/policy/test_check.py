"""The policy check in a real run (M9, M10, M32): no tool runs without a decision, a denied call
never reaches the server, and *ask* pauses the run until the requester answers."""

import uuid
from pathlib import Path

import pytest
from fakes.runtime import CATALOG, OUTSIDER, Harness, approval, message, pending_call_id, write_spec
from psycopg_pool import AsyncConnectionPool

from coworkers_platform.audit import AuditRow, for_run
from coworkers_platform.runs import load_run, submit

pytestmark = pytest.mark.db


async def _entries(pool: AsyncConnectionPool) -> tuple[uuid.UUID, list[AuditRow]]:
    async with pool.connection() as conn:
        cur = await conn.execute("SELECT id FROM runs")
        [(run_id,)] = await cur.fetchall()
        return run_id, await for_run(conn, run_id)


def _decisions(entries: list[AuditRow]) -> list[tuple[str | None, str]]:
    return [(e.tool, e.body["effect"]) for e in entries if e.kind == "policy_decision"]


async def test_every_tool_call_follows_a_policy_decision(db_url: str, tmp_path: Path) -> None:
    write_spec(tmp_path)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(), config_dir=tmp_path, catalog=CATALOG)
        h = Harness(pool, tmp_path, "file")
        await h.drain()
        _, entries = await _entries(pool)
    assert [c["tool"] for c in h.fake.calls] == ["search_issues", "create_issue"]
    decided = {e.tool_call_id for e in entries if e.kind == "policy_decision"}
    calls = [e for e in entries if e.kind == "tool_call"]
    assert len(calls) == 2
    assert all(c.tool_call_id in decided for c in calls)
    assert _decisions(entries) == [
        ("redmine.search_issues", "allow"),
        ("redmine.create_issue", "allow"),
    ]


@pytest.mark.parametrize(
    ("plan", "by", "expected_calls", "decisions"),
    [
        # Outside the team: the team's policy lets him search, not file a ticket.
        (
            "file",
            OUTSIDER,
            ["search_issues"],
            [("redmine.search_issues", "allow"), ("redmine.create_issue", "deny")],
        ),
        # A tool that declares no risk class never runs (M4).
        ("unclassified", None, [], [("redmine.unclassified", "deny")]),
    ],
)
async def test_a_denied_call_never_reaches_the_server(
    db_url: str,
    tmp_path: Path,
    plan: str,
    by: str | None,
    expected_calls: list[str],
    decisions: list[tuple[str, str]],
) -> None:
    write_spec(tmp_path)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(
            pool, message(**({"by": by} if by else {})), config_dir=tmp_path, catalog=CATALOG
        )
        h = Harness(pool, tmp_path, plan)
        await h.drain()
        run_id, entries = await _entries(pool)
        async with pool.connection() as conn:
            run = await load_run(conn, run_id)
    assert [c["tool"] for c in h.fake.calls] == expected_calls
    assert _decisions(entries) == decisions
    assert run is not None and run.status == "done"  # the model saw the refusal and answered


@pytest.mark.parametrize("approved", [True, False])
async def test_a_hard_write_waits_for_the_requesters_answer(
    db_url: str, tmp_path: Path, approved: bool
) -> None:
    write_spec(tmp_path)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(), config_dir=tmp_path, catalog=CATALOG)
        h = Harness(pool, tmp_path, "approval")
        await h.drain()
        run_id, entries = await _entries(pool)
        async with pool.connection() as conn:
            run = await load_run(conn, run_id)
        assert run is not None and run.status == "waiting" and run.conversation
        assert [c["tool"] for c in h.fake.calls] == ["search_issues"]
        assert _decisions(entries)[-1] == ("redmine.close_issue", "ask")

        call_id = pending_call_id(run.conversation)
        answer = approval(run_id, call_id, approved=approved)
        assert await submit(pool, answer, config_dir=tmp_path, catalog=CATALOG) == "answered"
        await h.drain()
        _, entries = await _entries(pool)
        async with pool.connection() as conn:
            run = await load_run(conn, run_id)
    closed = [c for c in h.fake.calls if c["tool"] == "close_issue"]
    assert run is not None and run.status == "done"
    if approved:
        assert [c["act_as"] for c in closed] == ["carol.wu"]
        last = [e for e in entries if e.kind == "policy_decision"][-1]
        assert (last.body["effect"], last.body["approved"]) == ("ask", True)
    else:
        assert closed == []


async def test_a_run_nobody_asked_for_never_waits_for_an_approval(
    db_url: str, tmp_path: Path
) -> None:
    """A scheduled run has nobody to approve a risky call, so *ask* is a refusal the model sees,
    audit-logged with the rule that asked, and the run finishes instead of waiting (D40)."""
    write_spec(tmp_path)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(by=None), config_dir=tmp_path, catalog=CATALOG)
        h = Harness(pool, tmp_path, "approval")
        await h.drain()
        run_id, entries = await _entries(pool)
        async with pool.connection() as conn:
            run = await load_run(conn, run_id)
    assert run is not None and run.status == "done"
    assert [c["tool"] for c in h.fake.calls] == ["search_issues"]
    last = [e for e in entries if e.kind == "policy_decision"][-1]
    assert (last.tool, last.body["effect"], last.body["asked"]) == (
        "redmine.close_issue",
        "deny",
        True,
    )
