"""Run data as people read it, filtered by the reader (M13). The audit view, run inspection and,
later, ``/agent runs`` (F43) all go through here.

The boundary is the person, not the team (D4): a run's content is visible to its requester and
to platform admins, and to nobody else, because a run can read private sources its requester
can reach. Every admin view is audit-logged. This module reads ``runs`` with its own query and
the audit log through ``audit``'s query module, so it doesn't depend on the modules that write
them; a change to the ``runs`` columns needs a test here.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import class_row

from coworkers_platform.audit import AuditRow, for_run, record
from coworkers_platform.identity import Principal


@dataclass(frozen=True)
class RunSummary:
    id: uuid.UUID
    team: str
    requester: str | None
    agent: str
    spec_version: str
    status: str
    error: dict[str, Any] | None


@dataclass(frozen=True)
class RunView:
    run: RunSummary
    entries: list[AuditRow]
    as_admin: bool  # read by a platform admin who isn't the requester; the view was logged


async def audit_view(
    conn: AsyncConnection, run_id: uuid.UUID, reader: str, admins: Collection[str]
) -> RunView | None:
    """The run and its audit entries, if ``reader`` may see them; ``None`` otherwise. A run that
    doesn't exist gets the same answer, so the result leaks nothing about other people's runs."""
    async with conn.cursor(row_factory=class_row(RunSummary)) as cur:
        await cur.execute(
            "SELECT id, team, requester, agent, spec_version, status, error FROM runs"
            " WHERE id = %s",
            (run_id,),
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
        body={"reader": reader, "as": "platform admin"},
    )
    return RunView(run, await for_run(conn, run_id), as_admin=True)


__all__ = ["RunSummary", "RunView", "audit_view"]
