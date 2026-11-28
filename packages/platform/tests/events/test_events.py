"""The event envelope: the kind picks the payload, and a duplicate source event is dropped."""

from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest
from pydantic import ValidationError

from foo_platform.events import ApprovalPayload, Event, MessagePayload, accept


def _event(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "source": "mattermost",
        "kind": "message",
        "dedup_key": "mattermost:post:abc",
        "occurred_at": datetime(2026, 11, 29, tzinfo=UTC),
        "agent": "triage",
        "team": "eng-api-gateway",
        "requester": "carol.wu",
        "payload": {"text": "File a ticket"},
    }
    return base | overrides


APPROVAL = {
    "run_id": "0190a000-0000-7000-8000-000000000000",
    "tool_call_id": "c1",
    "approved": True,
}


@pytest.mark.parametrize(
    ("overrides", "payload_type"),
    [({}, MessagePayload), ({"kind": "approval", "payload": APPROVAL}, ApprovalPayload)],
)
def test_the_kind_picks_the_payload(overrides: dict[str, Any], payload_type: type) -> None:
    assert isinstance(Event.model_validate(_event(**overrides)).payload, payload_type)


@pytest.mark.parametrize(
    "overrides",
    [
        {"kind": "approval"},  # a message payload under the approval kind
        {"payload": APPROVAL},  # an approval payload under the message kind
        {"version": 2},
        {"surprise": 1},
        {"occurred_at": datetime(2026, 11, 29)},
    ],
)
def test_a_malformed_event_is_refused(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Event.model_validate(_event(**overrides))


@pytest.mark.db
async def test_a_duplicate_event_is_dropped(db_url: str) -> None:
    async with await psycopg.AsyncConnection.connect(db_url, autocommit=True) as conn:
        assert await accept(conn, Event.model_validate(_event()))
        assert not await accept(conn, Event.model_validate(_event()))  # new id, same dedup_key
        cur = await conn.execute("SELECT count(*) FROM events")
        assert await cur.fetchone() == (1,)
