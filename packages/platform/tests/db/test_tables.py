"""What the MS1 tables enforce themselves: the audit log is append-only, and a write key is
unique within a run (S3, M15)."""

import uuid

import psycopg
import pytest

pytestmark = pytest.mark.db


async def _run(conn: psycopg.AsyncConnection) -> uuid.UUID:
    event_id, run_id = uuid.uuid7(), uuid.uuid7()
    await conn.execute(
        "INSERT INTO events (id, version, source, kind, dedup_key, occurred_at, agent, team)"
        " VALUES (%s, 1, 'mattermost', 'message', %s, now(), 'triage', 'eng-api-gateway')",
        (event_id, f"mattermost:post:{event_id}"),
    )
    await conn.execute(
        "INSERT INTO runs (id, event_id, team, agent, spec_version)"
        " VALUES (%s, %s, 'eng-api-gateway', 'triage', 'v')",
        (run_id, event_id),
    )
    return run_id


async def _audit(conn: psycopg.AsyncConnection, run_id: uuid.UUID, write_key: str | None) -> None:
    await conn.execute(
        "INSERT INTO audit_log (run_id, team, agent, kind, schema_version, write_key)"
        " VALUES (%s, 'eng-api-gateway', 'triage', 'tool_call', 1, %s)",
        (run_id, write_key),
    )


@pytest.mark.parametrize("statement", ["UPDATE audit_log SET kind = 'x'", "DELETE FROM audit_log"])
async def test_the_audit_log_refuses_changes(db_url: str, statement: str) -> None:
    async with await psycopg.AsyncConnection.connect(db_url, autocommit=True) as conn:
        await _audit(conn, await _run(conn), None)
        with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
            await conn.execute(statement.encode())


async def test_a_write_key_is_unique_within_a_run(db_url: str) -> None:
    async with await psycopg.AsyncConnection.connect(db_url, autocommit=True) as conn:
        run_a, run_b = await _run(conn), await _run(conn)
        await _audit(conn, run_a, "k1")
        await _audit(conn, run_b, "k1")  # another run may make the same call
        await _audit(conn, run_a, None)  # entries without a key never clash
        await _audit(conn, run_a, None)
        with pytest.raises(psycopg.errors.UniqueViolation):
            await _audit(conn, run_a, "k1")
