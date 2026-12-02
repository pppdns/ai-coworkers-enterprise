"""Run data as people read it, filtered by the reader (M13). The audit view, run inspection, the
web console (R16) and, later, ``/agent runs`` (F43) all go through here.

The boundary is the person, not the team (D4): a run's content is visible to its requester and
to platform admins, and to nobody else, because a run can read private sources its requester
can reach. Every admin view of another person's run is audit-logged. This module reads ``runs``
with its own queries and the audit log through ``audit``'s query module, so it doesn't depend on
the modules that write them; a change to the ``runs`` columns needs a test here.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg import AsyncConnection, sql
from psycopg.rows import class_row

from coworkers_platform.audit import AuditRow, for_run, record
from coworkers_platform.identity import Principal

_COLUMNS = (
    "id, team, requester, requester_team, agent, spec_version, status, error,"
    " created_at, updated_at"
)
STATUSES = ("queued", "running", "waiting", "done", "failed")  # runs.status (0002_runs.sql)


@dataclass(frozen=True)
class RunSummary:
    id: uuid.UUID
    team: str  # the agent's owning team
    requester: str | None  # None: a run nobody asked for, such as a scheduled one
    requester_team: str | None
    agent: str
    spec_version: str
    status: str
    error: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class RunView:
    run: RunSummary
    entries: list[AuditRow]
    as_admin: bool  # read by a platform admin who isn't the requester; the view was logged

    @property
    def pending(self) -> list[AuditRow]:
        """The approvals the run waits on: each ``approval_asked`` with no answer yet."""
        if self.run.status != "waiting":
            return []
        answered = {e.tool_call_id for e in self.entries if e.kind == "approval_answered"}
        return [
            e for e in self.entries if e.kind == "approval_asked" and e.tool_call_id not in answered
        ]


async def audit_view(
    conn: AsyncConnection,
    run_id: uuid.UUID,
    reader: str,
    admins: Collection[str],
    *,
    via: str = "cli",
) -> RunView | None:
    """The run and its audit entries, if ``reader`` may see them; ``None`` otherwise. A run that
    doesn't exist gets the same answer, so the result leaks nothing about other people's runs.
    ``via`` names where the view was made (``cli``, ``console``), for the audit entry."""
    async with conn.cursor(row_factory=class_row(RunSummary)) as cur:
        await cur.execute(
            sql.SQL("SELECT {} FROM runs WHERE id = %s").format(sql.SQL(_COLUMNS)), (run_id,)
        )
        run = await cur.fetchone()
    if run is None:
        return None
    if run.requester is not None and reader == run.requester:
        return RunView(run, await for_run(conn, run_id), as_admin=False)
    if reader not in admins:
        return None
    await record(
        conn,
        run_id=run.id,
        principal=Principal(run.requester, run.agent, run.team),
        kind="run_viewed",
        body={"reader": reader, "as": "platform admin", "via": via},
    )
    return RunView(run, await for_run(conn, run_id), as_admin=True)


async def list_runs(
    conn: AsyncConnection,
    reader: str,
    admins: Collection[str],
    *,
    status: str | None = None,
    agent: str | None = None,
    team: str | None = None,
    requester: str | None = None,
    before: uuid.UUID | None = None,
    limit: int = 50,
) -> list[RunSummary]:
    """The runs ``reader`` may see, newest first: every run for a platform admin, their own for
    anyone else. Metadata only, no content, so listing isn't logged; ``audit_view`` is. Run IDs
    are UUIDv7, so ``before`` (the last ID of the page before) pages by time on the key."""
    where: list[sql.Composable] = []
    args: list[Any] = []
    if reader not in admins:
        where.append(sql.SQL("requester = %s"))
        args.append(reader)
    for column, value in (
        ("status", status),
        ("agent", agent),
        ("team", team),
        ("requester", requester),
    ):
        if value:
            where.append(sql.SQL("{} = %s").format(sql.Identifier(column)))
            args.append(value)
    if before is not None:
        where.append(sql.SQL("id < %s"))
        args.append(before)
    query = sql.SQL("SELECT {} FROM runs{} ORDER BY id DESC LIMIT %s").format(
        sql.SQL(_COLUMNS),
        sql.SQL(" WHERE ") + sql.SQL(" AND ").join(where) if where else sql.SQL(""),
    )
    async with conn.cursor(row_factory=class_row(RunSummary)) as cur:
        await cur.execute(query, [*args, max(1, min(limit, 200))])
        return await cur.fetchall()


__all__ = ["STATUSES", "RunSummary", "RunView", "audit_view", "list_runs"]
