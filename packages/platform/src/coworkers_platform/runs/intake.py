"""Events in, runs and jobs out (M19, M18). Each happens in one transaction with its event, so
a duplicate event (dropped by its ``dedup_key``) never makes a second run or job (M15)."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Literal

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from coworkers_platform import audit, events, jobs
from coworkers_platform.events import ApprovalPayload, Event
from coworkers_platform.identity import (
    Directory,
    DirectoryError,
    Principal,
    TeamFileDirectory,
)
from coworkers_platform.management import Catalog, SpecError, load_spec
from coworkers_platform.runs import store

Outcome = Literal["started", "answered", "duplicate", "refused"]


class IntakeError(Exception):
    pass


async def submit(
    pool: AsyncConnectionPool,
    event: Event,
    *,
    config_dir: Path,
    catalog: Catalog,
    directory: Directory | None = None,
) -> Outcome:
    """Accept one event. ``refused`` means it was stored but does nothing, such as an answer
    from someone other than the requester (S13) or for a call the run doesn't wait on. A
    message for an agent that's off (D32) is an ``IntakeError`` with the reason. ``directory``
    gives the requester's own team (D33); None means nobody is in a team."""
    requester_team = None
    if event.kind == "message" and event.requester:
        # Before the transaction: the directory may be a tool, asked over the network.
        requester_team = await _team_of(event.requester, directory or TeamFileDirectory(None))
    async with pool.connection() as conn, conn.transaction():
        if not await events.accept(conn, event):
            return "duplicate"
        if event.kind == "message":
            await _start(conn, event, config_dir, catalog, requester_team)
            return "started"
        assert isinstance(event.payload, ApprovalPayload)
        ok = await _approve(conn, event, event.payload)
        return "answered" if ok else "refused"


async def _team_of(login: str, directory: Directory) -> str | None:
    """The requester's own team, for the run's record (M44): None when they're in none or in
    several, or when it can't be read. Policy asks the directory again on every job."""
    try:
        teams = await directory.teams_of(login)
    except SpecError, DirectoryError:  # not a failed intake
        return None
    return next(iter(teams)) if len(teams) == 1 else None


async def _start(
    conn: AsyncConnection,
    event: Event,
    config_dir: Path,
    catalog: Catalog,
    requester_team: str | None,
) -> None:
    try:
        # A removed spec stops new runs (M17). The start job records the version it runs.
        loaded = load_spec(config_dir, event.team, event.agent, catalog)
    except SpecError as e:
        raise IntakeError(str(e)) from e
    if loaded.off is not None:
        raise IntakeError(f"the agent {event.team}/{event.agent} is off: it {loaded.off}")
    principal = Principal(event.requester, event.agent, event.team)
    run_id = uuid.uuid7()
    await store.insert(
        conn,
        run_id=run_id,
        event_id=event.id,
        principal=principal,
        spec_version=loaded.version,
        reply_to=event.reply_to,
        requester_team=requester_team,  # the requester's own, apart from the owner's (M44)
    )
    await jobs.enqueue(
        conn,
        run_id=run_id,
        event_id=event.id,
        team=principal.team,
        requester=principal.requester,
        kind="start",
    )


async def _approve(conn: AsyncConnection, event: Event, payload: ApprovalPayload) -> bool:
    run = await store.load(conn, payload.run_id, lock=True)
    if run is None or run.requester is None or event.requester != run.requester:
        return False  # only the requester approves (S13)
    answer = {"kind": "approval", "approved": payload.approved, "reason": payload.reason}
    return await _answer(conn, run, payload.tool_call_id, answer, event_id=event.id)


async def deliver_result(
    pool: AsyncConnectionPool, run_id: uuid.UUID, tool_call_id: str, result: Any
) -> bool:
    """A late result for a call the run deferred (M14, D23). Its event ``kind`` comes with the
    coding handoff (F21); until then the result is delivered by this call."""
    async with pool.connection() as conn, conn.transaction():
        run = await store.load(conn, run_id, lock=True)
        if run is None:
            return False
        return await _answer(conn, run, tool_call_id, {"kind": "result", "result": result})


async def _answer(
    conn: AsyncConnection,
    run: store.RunRow,
    tool_call_id: str,
    answer: dict[str, Any],
    *,
    event_id: uuid.UUID | None = None,
) -> bool:
    """Record one answer; once every call the run waits on has one, queue its continuation.
    Approvals and late results share this one wait (M14)."""
    conversation = run.loaded_conversation()
    pending = conversation.deferred_tool_requests if conversation else None
    if run.status != "waiting" or pending is None:
        return False
    kinds = {c.tool_call_id: "approval" for c in pending.approvals}
    kinds |= {c.tool_call_id: "result" for c in pending.calls}
    if kinds.get(tool_call_id) != answer["kind"] or tool_call_id in run.answers:
        return False
    answers = await store.add_answer(conn, run.id, tool_call_id, answer)
    await audit.record(
        conn,
        run_id=run.id,
        principal=run.principal,
        kind="approval_answered" if answer["kind"] == "approval" else "tool_result_delivered",
        tool_call_id=tool_call_id,
        body=answer,
    )
    if set(kinds) <= set(answers):
        await store.set_status(conn, run.id, "queued")
        await jobs.enqueue(
            conn,
            run_id=run.id,
            event_id=event_id,
            team=run.team,
            requester=run.requester,
            kind="continue",
        )
    return True
