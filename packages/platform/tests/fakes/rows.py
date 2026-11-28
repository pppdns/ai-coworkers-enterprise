"""Minimal rows for DB tests of modules below ``runs``, which can't create runs themselves."""

from __future__ import annotations

import uuid

from psycopg import AsyncConnection

TEAM, AGENT = "eng-api-gateway", "triage"


async def insert_run(conn: AsyncConnection, requester: str | None = "carol.wu") -> uuid.UUID:
    event_id, run_id = uuid.uuid7(), uuid.uuid7()
    await conn.execute(
        "INSERT INTO events (id, version, source, kind, dedup_key, occurred_at, agent, team,"
        " requester) VALUES (%s, 1, 'mattermost', 'message', %s, now(), %s, %s, %s)",
        (event_id, f"mattermost:post:{event_id}", AGENT, TEAM, requester),
    )
    await conn.execute(
        "INSERT INTO runs (id, event_id, team, requester, agent, spec_version)"
        " VALUES (%s, %s, %s, %s, %s, 'v')",
        (run_id, event_id, TEAM, requester, AGENT),
    )
    return run_id
