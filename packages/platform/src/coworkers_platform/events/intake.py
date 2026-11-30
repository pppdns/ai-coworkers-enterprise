"""Writing accepted events; a second event with the same ``dedup_key`` is dropped (M15)."""

from __future__ import annotations

import uuid

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from coworkers_platform.events.model import Event


async def get(conn: AsyncConnection, event_id: uuid.UUID) -> Event | None:
    cur = await conn.execute(
        "SELECT version, id, source, kind, dedup_key, occurred_at, agent, team, requester,"
        " reply_to, payload FROM events WHERE id = %s",
        (event_id,),
    )
    row = await cur.fetchone()
    if row is None:
        return None
    names = (
        "version",
        "id",
        "source",
        "kind",
        "dedup_key",
        "occurred_at",
        "agent",
        "team",
        "requester",
        "reply_to",
        "payload",
    )
    return Event.model_validate(dict(zip(names, row, strict=True)))


async def accept(conn: AsyncConnection, event: Event) -> bool:
    """Store the event; False if one with its ``dedup_key`` is already stored."""
    cur = await conn.execute(
        "INSERT INTO events (id, version, source, kind, dedup_key, occurred_at, agent, team,"
        " requester, reply_to, payload)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (dedup_key) DO NOTHING",
        (
            event.id,
            event.version,
            event.source,
            event.kind,
            event.dedup_key,
            event.occurred_at,
            event.agent,
            event.team,
            event.requester,
            Jsonb(event.reply_to) if event.reply_to is not None else None,
            Jsonb(event.payload.model_dump(mode="json")),
        ),
    )
    return cur.rowcount == 1
