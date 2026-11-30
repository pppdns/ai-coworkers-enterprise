"""The event envelope: the kind picks the payload. Dropping duplicates is tested in runs."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from coworkers_platform.events import ApprovalPayload, Event, MessagePayload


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
