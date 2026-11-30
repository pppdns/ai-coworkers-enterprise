"""The chat interface (M3) and its fake (M37)."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

log = logging.getLogger(__name__)

ReplyTo = dict[str, Any] | None  # where the request came from; only the adapter reads it


@dataclass(frozen=True)
class PendingCall:
    """One tool call a run waits on, as an approval card shows it (M10)."""

    tool_call_id: str
    tool: str
    args: dict[str, Any]
    kind: str  # "approval" or "external" (a late result, M14)


@dataclass(frozen=True)
class ThreadPost:
    """An earlier post in the request's thread, the run's memory (M20)."""

    author: str  # a login
    text: str
    by_agent: bool  # the agent's own earlier answer


class ChatInterface(Protocol):
    def link(self, reply_to: ReplyTo) -> str | None:
        """A link people can open to the request's thread, for what the agent files about it
        (UC6), or ``None``."""
        ...

    def thread_id(self, reply_to: ReplyTo) -> str | None:
        """The request's thread, the same for every run asked in it, or ``None``. Traces group
        a thread's runs by it, as one session in Phoenix (M25)."""
        ...

    async def thread(self, reply_to: ReplyTo) -> list[ThreadPost]:
        """The thread's posts before the request, oldest first, without the platform's own
        progress posts and cards."""
        ...

    async def progress(self, reply_to: ReplyTo, run_id: uuid.UUID, step: str) -> None:
        """Add a step to the run's progress post (D9). Names only, never content."""
        ...

    async def post_reply(
        self, reply_to: ReplyTo, run_id: uuid.UUID, text: str, *, private: bool
    ) -> None:
        """``private``: the answer used a source not everyone may read (S22). It still goes
        where it was asked (D27), with a note saying so."""
        ...

    async def post_approval_request(
        self, reply_to: ReplyTo, run_id: uuid.UUID, calls: list[PendingCall], *, private: bool
    ) -> None: ...

    async def post_failure(self, reply_to: ReplyTo, run_id: uuid.UUID, reason: str) -> None: ...


@dataclass
class FakeChat:
    """Records every post in memory, in order: ``(kind, run_id, content)``. Progress steps,
    and which runs posted privately, are kept apart."""

    posts: list[tuple[str, uuid.UUID, Any]] = field(default_factory=list)
    steps: list[tuple[uuid.UUID, str]] = field(default_factory=list)
    private: set[uuid.UUID] = field(default_factory=set)
    threads: dict[str, list[ThreadPost]] = field(default_factory=dict)  # by reply_to["root_id"]

    def _post(self, kind: str, run_id: uuid.UUID, content: Any, *, private: bool = False) -> None:
        self.posts.append((kind, run_id, content))
        if private:
            self.private.add(run_id)
        log.info("chat post", extra={"post_kind": kind, "run_id": str(run_id)})

    def link(self, reply_to: ReplyTo) -> str | None:
        root = (reply_to or {}).get("root_id")
        return f"https://chat.example/pl/{root}" if root else None

    def thread_id(self, reply_to: ReplyTo) -> str | None:
        return (reply_to or {}).get("root_id") or None

    async def thread(self, reply_to: ReplyTo) -> list[ThreadPost]:
        return list(self.threads.get((reply_to or {}).get("root_id", ""), []))

    async def progress(self, reply_to: ReplyTo, run_id: uuid.UUID, step: str) -> None:
        self.steps.append((run_id, step))

    async def post_reply(
        self, reply_to: ReplyTo, run_id: uuid.UUID, text: str, *, private: bool
    ) -> None:
        self._post("reply", run_id, text, private=private)

    async def post_approval_request(
        self, reply_to: ReplyTo, run_id: uuid.UUID, calls: list[PendingCall], *, private: bool
    ) -> None:
        self._post("approval_request", run_id, calls, private=private)

    async def post_failure(self, reply_to: ReplyTo, run_id: uuid.UUID, reason: str) -> None:
        self._post("failure", run_id, reason)
