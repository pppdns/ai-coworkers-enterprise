"""SQL for the ``jobs`` table, its only writer (M43)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal, LiteralString

from psycopg import AsyncConnection, sql
from psycopg.rows import class_row

# Workers LISTEN here; enqueue NOTIFYs at commit, so a worker wakes without polling (S2).
CHANNEL = "coworkers_jobs"

Kind = Literal["start", "continue"]


@dataclass(frozen=True)
class Job:
    id: int
    run_id: uuid.UUID
    event_id: uuid.UUID | None
    team: str
    requester: str | None
    kind: str
    attempts: int


async def enqueue(
    conn: AsyncConnection,
    *,
    run_id: uuid.UUID,
    team: str,
    requester: str | None,
    kind: Kind,
    event_id: uuid.UUID | None = None,
) -> int:
    cur = await conn.execute(
        "INSERT INTO jobs (run_id, event_id, team, requester, kind)"
        " VALUES (%s, %s, %s, %s, %s) RETURNING id",
        (run_id, event_id, team, requester, kind),
    )
    row = await cur.fetchone()
    assert row is not None
    await conn.execute(sql.SQL("NOTIFY {}").format(sql.Identifier(CHANNEL)))
    return row[0]


async def claim(conn: AsyncConnection, owner: str, lease_seconds: float) -> Job | None:
    """Take the oldest job that's ready, or one whose lease ran out, and lease it to ``owner``."""
    async with conn.cursor(row_factory=class_row(Job)) as cur:
        await cur.execute(
            "WITH next AS ("
            "  SELECT id FROM jobs"
            "  WHERE (status = 'queued' AND available_at <= now())"
            "     OR (status = 'running' AND lease_expires_at < now())"
            "  ORDER BY available_at, id"
            "  LIMIT 1 FOR UPDATE SKIP LOCKED)"
            " UPDATE jobs SET status = 'running', attempts = attempts + 1, lease_owner = %s,"
            "   lease_expires_at = now() + make_interval(secs => %s), updated_at = now()"
            " FROM next WHERE jobs.id = next.id RETURNING jobs.id, jobs.run_id, jobs.event_id,"
            " jobs.team, jobs.requester, jobs.kind, jobs.attempts",
            (owner, lease_seconds),
        )
        return await cur.fetchone()


async def renew(conn: AsyncConnection, job_id: int, owner: str, lease_seconds: float) -> bool:
    """Extend the lease; False if ``owner`` lost it (it expired and another worker took the job)."""
    cur = await conn.execute(
        "UPDATE jobs SET lease_expires_at = now() + make_interval(secs => %s), updated_at = now()"
        " WHERE id = %s AND lease_owner = %s AND status = 'running'",
        (lease_seconds, job_id, owner),
    )
    return cur.rowcount == 1


async def _settle(
    conn: AsyncConnection,
    job_id: int,
    owner: str,
    changes: LiteralString,
    params: tuple[object, ...],
) -> bool:
    query = sql.SQL(
        "UPDATE jobs SET {}, lease_owner = NULL, lease_expires_at = NULL, updated_at = now()"
        " WHERE id = %s AND lease_owner = %s AND status = 'running'"
    ).format(sql.SQL(changes))
    cur = await conn.execute(query, (*params, job_id, owner))
    return cur.rowcount == 1


async def finish(conn: AsyncConnection, job_id: int, owner: str) -> bool:
    return await _settle(conn, job_id, owner, "status = 'done'", ())


async def fail(conn: AsyncConnection, job_id: int, owner: str, error: str) -> bool:
    return await _settle(conn, job_id, owner, "status = 'failed', last_error = %s", (error,))


async def retry_later(
    conn: AsyncConnection, job_id: int, owner: str, delay_seconds: float, error: str
) -> bool:
    return await _settle(
        conn,
        job_id,
        owner,
        "status = 'queued', last_error = %s, available_at = now() + make_interval(secs => %s)",
        (error, delay_seconds),
    )
