"""The chat interface runs reach people through (M3), and its fake (M37). The Mattermost
adapter arrives in MS3; until then the worker uses the fake, which also logs each post."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

log = logging.getLogger(__name__)

ReplyTo = dict[str, Any] | None  # channel, thread and post; only the adapter reads it


@dataclass(frozen=True)
class PendingCall:
    """One tool call a run waits on, as an approval card shows it (M10)."""

    tool_call_id: str
    tool: str
    args: dict[str, Any]
    kind: str  # "approval" or "external" (a late result, M14)


class ChatInterface(Protocol):
    async def post_reply(self, reply_to: ReplyTo, run_id: uuid.UUID, text: str) -> None: ...

    async def post_approval_request(
        self, reply_to: ReplyTo, run_id: uuid.UUID, calls: list[PendingCall]
    ) -> None: ...

    async def post_failure(self, reply_to: ReplyTo, run_id: uuid.UUID, reason: str) -> None: ...


@dataclass
class FakeChat:
    """Records every post in memory, in order: ``(kind, run_id, content)``."""

    posts: list[tuple[str, uuid.UUID, Any]] = field(default_factory=list)

    def _post(self, kind: str, run_id: uuid.UUID, content: Any) -> None:
        self.posts.append((kind, run_id, content))
        log.info("chat post", extra={"post_kind": kind, "run_id": str(run_id)})

    async def post_reply(self, reply_to: ReplyTo, run_id: uuid.UUID, text: str) -> None:
        self._post("reply", run_id, text)

    async def post_approval_request(
        self, reply_to: ReplyTo, run_id: uuid.UUID, calls: list[PendingCall]
    ) -> None:
        self._post("approval_request", run_id, calls)

    async def post_failure(self, reply_to: ReplyTo, run_id: uuid.UUID, reason: str) -> None:
        self._post("failure", run_id, reason)


from foo_platform.chat.mattermost import ACTIONS_KEY_SECRET, bot_secret

__all__ = [
    "ACTIONS_KEY_SECRET",
    "ChatInterface",
    "FakeChat",
    "PendingCall",
    "ReplyTo",
    "bot_secret",
]
