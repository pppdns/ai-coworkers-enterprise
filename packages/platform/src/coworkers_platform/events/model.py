"""Version 1 of the event envelope (ARCHITECTURE.md#events)."""

from __future__ import annotations

import uuid
from typing import Any, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class MessagePayload(BaseModel):
    """``kind: message``: the text that starts a run."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    text: str


class ApprovalPayload(BaseModel):
    """``kind: approval``: the requester's answer to one tool call a run waits on."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    run_id: uuid.UUID
    tool_call_id: str
    approved: bool
    reason: str | None = None


_PAYLOADS: dict[str, type[BaseModel]] = {"message": MessagePayload, "approval": ApprovalPayload}


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1] = 1
    id: uuid.UUID = Field(default_factory=uuid.uuid7)
    # The chat connector the event came through (R10), or "schedule" (F41).
    source: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    kind: Literal["message", "approval"]
    dedup_key: str = Field(min_length=1)
    occurred_at: AwareDatetime
    agent: str
    team: str
    requester: str | None = Field(default=None, min_length=1)  # a login; None for schedules
    reply_to: dict[str, Any] | None = None
    payload: MessagePayload | ApprovalPayload

    @model_validator(mode="before")
    @classmethod
    def _payload_by_kind(cls, data: Any) -> Any:
        # The kind picks the payload model, so a payload can't pass as the other kind's.
        if isinstance(data, dict) and isinstance(data.get("payload"), dict):
            model = _PAYLOADS.get(data.get("kind", ""))
            if model is not None:
                data = {**data, "payload": model.model_validate(data["payload"])}
        return data

    @model_validator(mode="after")
    def _payload_matches_kind(self) -> Self:
        if not isinstance(self.payload, _PAYLOADS[self.kind]):
            # ValueError, not TypeError: only ValueError becomes a ValidationError.
            raise ValueError(  # noqa: TRY004
                f"a {self.kind} event needs a {_PAYLOADS[self.kind].__name__}"
            )
        return self
