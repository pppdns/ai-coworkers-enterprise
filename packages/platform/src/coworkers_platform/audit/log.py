"""Writing and reading ``audit_log``, its only writer (M43). Append-only: a trigger refuses
updates and deletes. Bodies pass through the redactor, so no secret is stored (D13)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from opentelemetry import trace
from psycopg import AsyncConnection
from psycopg.rows import class_row
from psycopg.types.json import Jsonb

from coworkers_platform.identity import Principal
from coworkers_platform.telemetry import get_redactor

# Bump when a body's fields change meaning; readers branch on it, recovery never reads it.
SCHEMA_VERSION = 1

Kind = Literal[
    "run_started",
    "model_call",
    "policy_decision",  # the effect, the layer and rule that decided, every layer's answer (M9)
    "tool_call",  # with its result; a write that succeeded carries its write key (M15)
    "tool_call_repeated",  # a finished write came up again; the logged result was returned
    "approval_asked",
    "approval_answered",
    "tool_result_delivered",  # a late result for a deferred call (M14)
    "run_finished",
    "run_failed",
    "run_viewed",  # a platform admin read the run's data (M13); the body names the reader
]


@dataclass(frozen=True)
class AuditRow:
    id: int
    run_id: uuid.UUID
    team: str
    requester: str | None
    agent: str
    kind: str
    schema_version: int
    step: int | None
    tool: str | None
    tool_call_id: str | None
    write_key: str | None
    trace_id: str | None
    body: dict[str, Any]
    created_at: datetime


def _trace_id() -> str | None:
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


async def record(
    conn: AsyncConnection,
    *,
    run_id: uuid.UUID,
    principal: Principal,
    kind: Kind,
    step: int | None = None,
    tool: str | None = None,
    tool_call_id: str | None = None,
    write_key: str | None = None,
    body: dict[str, Any] | None = None,
) -> None:
    await conn.execute(
        "INSERT INTO audit_log (run_id, team, requester, agent, kind, schema_version, step,"
        " tool, tool_call_id, write_key, trace_id, body)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            run_id,
            principal.team,
            principal.requester,
            principal.agent,
            kind,
            SCHEMA_VERSION,
            step,
            tool,
            tool_call_id,
            write_key,
            _trace_id(),
            Jsonb(get_redactor().redact(body or {})),
        ),
    )


async def find_write(conn: AsyncConnection, run_id: uuid.UUID, write_key: str) -> AuditRow | None:
    """The tool-call entry of a write already made in this run with this key (M15)."""
    async with conn.cursor(row_factory=class_row(AuditRow)) as cur:
        await cur.execute(
            "SELECT * FROM audit_log WHERE run_id = %s AND write_key = %s", (run_id, write_key)
        )
        return await cur.fetchone()


async def for_run(conn: AsyncConnection, run_id: uuid.UUID) -> list[AuditRow]:
    """A run's entries in order. Unfiltered: people read them through ``rundata`` (M13)."""
    async with conn.cursor(row_factory=class_row(AuditRow)) as cur:
        await cur.execute("SELECT * FROM audit_log WHERE run_id = %s ORDER BY id", (run_id,))
        return await cur.fetchall()


async def read_restricted(conn: AsyncConnection, run_id: uuid.UUID) -> bool:
    """Whether the run read anything not everyone may see: a tool result its server didn't
    mark public, or a late result, which no server marks (M23). An answer built on it goes
    only to the requester (H8)."""
    cur = await conn.execute(
        "SELECT EXISTS (SELECT 1 FROM audit_log WHERE run_id = %s AND ("
        "(kind = 'tool_call' AND body->>'outcome' = 'ok'"
        " AND coalesce(body->>'audience', '') <> 'public')"
        " OR kind = 'tool_result_delivered'))",
        (run_id,),
    )
    row = await cur.fetchone()
    return bool(row and row[0])
