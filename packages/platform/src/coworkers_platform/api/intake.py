"""Chat in, events out (M19, R10): messages addressed to each agent's bot become ``message``
events, and approval-button clicks become ``approval`` events, through whichever chat connector
is on. ``runs.submit`` drops duplicates (M15), and only the requester's answer counts (S13)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from psycopg_pool import AsyncConnectionPool

from coworkers_platform.chat import ChatInterface, ChatUnavailable, Incoming
from coworkers_platform.events import ApprovalPayload, Event, MessagePayload
from coworkers_platform.identity import Directory
from coworkers_platform.management import Catalog, LoadedSpec
from coworkers_platform.runs import IntakeError, submit

log = logging.getLogger(__name__)

NOT_STARTED = (
    "I couldn't start on this: {reason}. Please try again in a new message; if it keeps "
    "happening, tell the platform team."
)
NOT_YOURS = "Only the person who asked can answer this, and only once."
BAD_BUTTON = "This button isn't valid any more."
TRY_AGAIN = "I couldn't take that answer; please try again."

Submit = Callable[..., Awaitable[str]]


@dataclass
class ChatIntake:
    pool: AsyncConnectionPool
    config_dir: Path
    catalog: Catalog  # the connectors, which runs' specs resolve against
    chat: ChatInterface
    agents: Mapping[str, LoadedSpec]  # bot → its agent; only the agents that are on
    submit: Submit = submit  # tests replace it
    directory: Directory | None = None  # the requester's own team, for the run's record (D33)
    _tasks: list[asyncio.Task[None]] = field(default_factory=list)

    def start(self) -> None:
        for bot in self.chat.bots:
            if bot in self.agents:
                task = asyncio.create_task(self.chat.listen(bot, self.on_message), name=bot)
                self._tasks.append(task)

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self.chat.aclose()

    async def _submit(self, event: Event) -> str:
        return await self.submit(
            self.pool,
            event,
            config_dir=self.config_dir,
            catalog=self.catalog,
            directory=self.directory,
        )

    async def on_message(self, msg: Incoming) -> None:
        loaded = self.agents.get(msg.bot)
        if loaded is None:
            return
        login = await self.chat.requester(msg.bot, msg.user_id)
        if login is None:
            return  # bots never start runs (D15)
        source = self.chat.name
        event = Event(
            source=source,
            kind="message",
            # Per agent: one message that mentions two agents starts a run for each.
            dedup_key=f"{source}:post:{msg.message_id}:{loaded.team}/{loaded.agent}",
            occurred_at=msg.occurred_at,
            agent=loaded.agent,
            team=loaded.team,
            requester=login,
            reply_to=msg.reply_to,
            payload=MessagePayload(text=msg.text),
        )
        try:
            outcome = await self._submit(event)
        except IntakeError as e:
            await self.chat.notice(msg.reply_to, NOT_STARTED.format(reason=e))
            return
        if outcome == "started":  # M35: picked up, before any work starts
            await self.chat.acknowledge(msg.reply_to)
            log.info("run started from chat", extra={"bot": msg.bot, "post": msg.message_id})

    async def on_action(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """An approval button's callback: the answer as an event, and the response."""
        click = self.chat.parse_action(body)
        if click is None or click.action.bot not in self.agents:
            return self.chat.refused(BAD_BUTTON)
        action, loaded = click.action, self.agents[click.action.bot]
        try:
            clicker = await self.chat.requester(action.bot, click.user_id)
        except ChatUnavailable:
            log.warning("couldn't look the clicker up", exc_info=True)
            return self.chat.refused(TRY_AGAIN)
        if clicker is None:
            return self.chat.refused(NOT_YOURS)
        event = Event(
            source=self.chat.name,
            kind="approval",
            # Per person: someone else's click, refused, mustn't use up the requester's.
            dedup_key=f"approval:{action.run_id}:{action.tool_call_id}:{clicker}",
            occurred_at=datetime.now(UTC),
            agent=loaded.agent,
            team=loaded.team,
            requester=clicker,
            payload=ApprovalPayload(
                run_id=action.run_id, tool_call_id=action.tool_call_id, approved=action.approved
            ),
        )
        if await self._submit(event) != "answered":
            return self.chat.refused(NOT_YOURS)
        verdict = f"{'Approved' if action.approved else 'Declined'} by @{clicker}"
        return await self.chat.answered(click, verdict)
