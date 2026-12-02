"""The chat interface (M3, R10) and its fake (M37).

A chat connector implements it: messages addressed to an agent's bot come in through it, and
everything a run says goes out through it, as the agent's own bot (AQ11). The core names no
chat tool; ``reply_to`` is the connector's own record of where a request came from, which only
it reads.
"""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from coworkers_platform.chat.actions import Action, sign_action, verify_action

log = logging.getLogger(__name__)

ReplyTo = dict[str, Any] | None  # where the request came from; only the adapter reads it

# The line an answer ends with when it drew on a restricted source and others may read it (D27).
SOURCE_NOTE = "_This answer uses a source that not everyone here may be able to read._"


class ChatUnavailable(Exception):
    """The chat tool didn't answer a lookup; the caller says so and the person tries again."""


@dataclass(frozen=True)
class Incoming:
    """A message a person addressed to an agent's bot: a mention, or a direct message."""

    bot: str
    message_id: str  # unique in the chat tool; the event's duplicate check uses it (M15)
    user_id: str  # the sender, in the chat tool's terms; ``requester`` turns it into a login
    text: str  # without the mention
    occurred_at: datetime
    reply_to: dict[str, Any]


@dataclass(frozen=True)
class Click:
    """An approval button's callback, its signed context verified (S13)."""

    action: Action
    user_id: str  # who clicked, in the chat tool's terms
    card: str | None = None  # the card's message, for its update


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


Handler = Callable[[Incoming], Awaitable[None]]


class ChatInterface(Protocol):
    # Intake (M19): the api listens for each agent's bot and answers button callbacks.

    @property
    def name(self) -> str:
        """The connector's name: events from it carry it as their ``source``."""
        ...

    @property
    def bots(self) -> list[str]:
        """The bots it can act as."""
        ...

    async def listen(self, bot: str, handle: Handler) -> None:
        """Hand each message a person addresses to ``bot`` to ``handle``, until cancelled. It
        reconnects on its own; a handler's error is logged and the next message read."""
        ...

    async def requester(self, bot: str, user_id: str) -> str | None:
        """The person's login (H4), or ``None`` for a bot or integration, which never start
        runs (D15). Raises ``ChatUnavailable`` when the chat tool can't say."""
        ...

    async def acknowledge(self, reply_to: ReplyTo) -> None:
        """Mark the request as picked up (M35), best effort."""
        ...

    async def channel(self, bot: str, name: str) -> ReplyTo:
        """Where a run nobody asked in a thread answers, such as a schedule's (F41): the channel
        ``name``, as ``bot``. Its answer is a new post there, made once per run. ``LookupError``
        when the bot can't see such a channel."""
        ...

    async def notice(self, reply_to: ReplyTo, text: str) -> None:
        """A short note in the request's thread, from the platform, not a run."""
        ...

    def parse_action(self, body: Mapping[str, Any]) -> Click | None:
        """An approval button's callback body, or ``None`` if it isn't a valid, signed one."""
        ...

    async def answered(self, click: Click, verdict: str) -> dict[str, Any]:
        """The callback's response once the answer counts: the card shows ``verdict`` and no
        buttons, so nobody answers twice."""
        ...

    def refused(self, text: str) -> dict[str, Any]:
        """The callback's response when the click changes nothing: ``text``, for the clicker
        only."""
        ...

    # What runs say (the worker).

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
        where it was asked (D27), with a note saying so. With no thread (``channel``), a new
        post in the channel, which a retry after a crash doesn't make again."""
        ...

    async def post_approval_request(
        self, reply_to: ReplyTo, run_id: uuid.UUID, calls: list[PendingCall], *, private: bool
    ) -> None: ...

    async def post_failure(self, reply_to: ReplyTo, run_id: uuid.UUID, reason: str) -> None: ...

    async def aclose(self) -> None: ...


@dataclass
class FakeChat:
    """The whole chat interface in memory (M37). Posts are recorded in order as
    ``(kind, run_id, content)``; progress steps, private runs, acknowledgements and notices
    apart. Tests feed messages with ``send`` and clicks with ``click``."""

    posts: list[tuple[str, uuid.UUID, Any]] = field(default_factory=list)
    steps: list[tuple[uuid.UUID, str]] = field(default_factory=list)
    private: set[uuid.UUID] = field(default_factory=set)
    threads: dict[str, list[ThreadPost]] = field(default_factory=dict)  # by reply_to["root_id"]
    users: dict[str, str | None] = field(default_factory=dict)  # user ID → login; None: a bot
    acknowledged: list[ReplyTo] = field(default_factory=list)
    notices: list[tuple[ReplyTo, str]] = field(default_factory=list)
    bot_names: list[str] = field(default_factory=list)
    key: str = field(default_factory=lambda: os.urandom(32).hex())  # signs its buttons
    _inbox: dict[str, asyncio.Queue[Incoming]] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return "fake"

    @property
    def bots(self) -> list[str]:
        return sorted(self.bot_names)

    def _post(self, kind: str, run_id: uuid.UUID, content: Any, *, private: bool = False) -> None:
        self.posts.append((kind, run_id, content))
        if private:
            self.private.add(run_id)
        log.info("chat post", extra={"post_kind": kind, "run_id": str(run_id)})

    # Intake.

    def _queue(self, bot: str) -> asyncio.Queue[Incoming]:
        return self._inbox.setdefault(bot, asyncio.Queue())

    async def send(self, message: Incoming) -> None:
        """A message for ``listen`` to hand on."""
        await self._queue(message.bot).put(message)

    async def listen(self, bot: str, handle: Handler) -> None:
        queue = self._queue(bot)
        while True:
            message = await queue.get()
            try:
                await handle(message)
            except Exception:
                log.exception("couldn't take a message", extra={"bot": bot})
            finally:
                queue.task_done()

    async def requester(self, bot: str, user_id: str) -> str | None:
        if user_id not in self.users:
            raise ChatUnavailable(f"no user {user_id}")
        return self.users[user_id]

    async def acknowledge(self, reply_to: ReplyTo) -> None:
        self.acknowledged.append(reply_to)

    async def notice(self, reply_to: ReplyTo, text: str) -> None:
        self.notices.append((reply_to, text))

    async def channel(self, bot: str, name: str) -> ReplyTo:
        return {"bot": bot, "channel": name}

    def click(self, action: Action, user_id: str, *, key: str | None = None) -> dict[str, Any]:
        """A button callback's body, signed with ``key`` (its own by default)."""
        return {"context": sign_action(key or self.key, action), "user_id": user_id}

    def parse_action(self, body: Mapping[str, Any]) -> Click | None:
        action = verify_action(self.key, body.get("context") or {})
        user_id = body.get("user_id")
        if action is None or not isinstance(user_id, str) or not user_id:
            return None
        return Click(action, user_id)

    async def answered(self, click: Click, verdict: str) -> dict[str, Any]:
        return {"verdict": verdict}

    def refused(self, text: str) -> dict[str, Any]:
        return {"refused": text}

    # What runs say.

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
        if not (reply_to or {}).get("root_id") and ("reply", run_id) in {
            (k, r) for k, r, _ in self.posts
        }:
            return  # a channel's post is made once per run, as Mattermost's is
        self._post("reply", run_id, text, private=private)

    async def post_approval_request(
        self, reply_to: ReplyTo, run_id: uuid.UUID, calls: list[PendingCall], *, private: bool
    ) -> None:
        self._post("approval_request", run_id, calls, private=private)

    async def post_failure(self, reply_to: ReplyTo, run_id: uuid.UUID, reason: str) -> None:
        self._post("failure", run_id, reason)

    async def aclose(self) -> None:
        return None
