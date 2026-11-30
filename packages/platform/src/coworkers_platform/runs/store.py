"""SQL for the ``runs`` table, its only writer (M43). One row per run, overwritten at each
save (M14); its history is the audit log (S3)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Literal

from psycopg import AsyncConnection
from psycopg.rows import class_row
from psycopg.types.json import Jsonb
from pydantic_ai import Conversation, ConversationTypeAdapter

from coworkers_platform.identity import Principal

Status = Literal["queued", "running", "waiting", "done", "failed"]


@dataclass(frozen=True)
class RunRow:
    id: uuid.UUID
    event_id: uuid.UUID
    team: str
    requester: str | None
    agent: str
    spec_version: str
    status: str
    conversation: dict[str, Any] | None
    answers: dict[str, Any]
    active_seconds: float
    reply_to: dict[str, Any] | None
    error: dict[str, Any] | None

    @property
    def principal(self) -> Principal:
        return Principal(self.requester, self.agent, self.team)

    def loaded_conversation(self) -> Conversation | None:
        if self.conversation is None:
            return None
        return ConversationTypeAdapter.validate_python(self.conversation)


def dump(conversation: Conversation) -> Jsonb:
    return Jsonb(ConversationTypeAdapter.dump_python(conversation, mode="json"))


async def insert(
    conn: AsyncConnection,
    *,
    run_id: uuid.UUID,
    event_id: uuid.UUID,
    principal: Principal,
    spec_version: str,
    reply_to: dict[str, Any] | None,
    requester_team: str | None = None,
) -> None:
    await conn.execute(
        "INSERT INTO runs (id, event_id, team, requester, agent, spec_version, reply_to,"
        " requester_team) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (
            run_id,
            event_id,
            principal.team,
            principal.requester,
            principal.agent,
            spec_version,
            Jsonb(reply_to) if reply_to is not None else None,
            requester_team,
        ),
    )


_SELECT = (
    "SELECT id, event_id, team, requester, agent, spec_version, status, conversation,"
    " answers, active_seconds, reply_to, error FROM runs WHERE id = %s"
)


async def load(conn: AsyncConnection, run_id: uuid.UUID, *, lock: bool = False) -> RunRow | None:
    async with conn.cursor(row_factory=class_row(RunRow)) as cur:
        await cur.execute(_SELECT + " FOR UPDATE" if lock else _SELECT, (run_id,))
        return await cur.fetchone()


async def save_conversation(
    conn: AsyncConnection, run_id: uuid.UUID, conversation: Conversation
) -> None:
    await conn.execute(
        "UPDATE runs SET conversation = %s, updated_at = now() WHERE id = %s",
        (dump(conversation), run_id),
    )


async def set_status(
    conn: AsyncConnection,
    run_id: uuid.UUID,
    status: Status,
    *,
    spec_version: str | None = None,
    error: dict[str, Any] | None = None,
    clear_answers: bool = False,
) -> None:
    await conn.execute(
        "UPDATE runs SET status = %s, spec_version = coalesce(%s, spec_version),"
        " error = coalesce(%s, error),"
        " answers = CASE WHEN %s THEN '{}'::jsonb ELSE answers END, updated_at = now()"
        " WHERE id = %s",
        (status, spec_version, Jsonb(error) if error else None, clear_answers, run_id),
    )


async def add_answer(
    conn: AsyncConnection, run_id: uuid.UUID, tool_call_id: str, answer: dict[str, Any]
) -> dict[str, Any]:
    cur = await conn.execute(
        "UPDATE runs SET answers = answers || jsonb_build_object(%s::text, %s::jsonb),"
        " updated_at = now() WHERE id = %s RETURNING answers",
        (tool_call_id, Jsonb(answer), run_id),
    )
    row = await cur.fetchone()
    assert row is not None
    return row[0]


async def add_active_seconds(conn: AsyncConnection, run_id: uuid.UUID, seconds: float) -> None:
    await conn.execute(
        "UPDATE runs SET active_seconds = active_seconds + %s, updated_at = now() WHERE id = %s",
        (seconds, run_id),
    )
