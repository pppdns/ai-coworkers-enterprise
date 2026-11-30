"""Mattermost in, events out (M19): posts from each bot's WebSocket become ``message`` events,
and approval-button clicks become ``approval`` events. ``runs.submit`` drops duplicates
(M15), and only the requester's answer counts (S13)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from psycopg_pool import AsyncConnectionPool

from coworkers_platform.chat import EYES, Incoming, MattermostChat, listen, verify_action
from coworkers_platform.events import ApprovalPayload, Event, MessagePayload
from coworkers_platform.management import Catalog, LoadedSpec
from coworkers_platform.runs import IntakeError, submit
from coworkers_platform.settings import Settings

log = logging.getLogger(__name__)

NOT_STARTED = (
    "I couldn't start on this: {reason}. Please try again in a new message; if it keeps "
    "happening, tell the platform team."
)
NOT_YOURS = "Only the person who asked can answer this, and only once."
BAD_BUTTON = "This button isn't valid any more."


@dataclass
class MattermostIntake:
    pool: AsyncConnectionPool
    settings: Settings
    catalog: Catalog  # the connectors, which runs' specs resolve against
    url: str  # where the app reaches Mattermost
    chat: MattermostChat
    agents: Mapping[str, LoadedSpec]  # bot → its agent; only the agents that are on
    actions_key: str | None
    _tasks: list[asyncio.Task[None]] = field(default_factory=list)

    def start(self) -> None:
        for bot in self.chat.bots:
            if bot in self.agents:
                self._tasks.append(asyncio.create_task(self._listen(bot), name=f"listen:{bot}"))

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self.chat.aclose()

    async def _listen(self, bot: str) -> None:
        token = self.chat.token(bot)
        while True:  # Mattermost may not be up yet: keep trying
            try:
                bot_id = await self.chat.bot_id(bot)
                await listen(self.url, bot, bot_id, token, self.on_post)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning(
                    "can't listen to Mattermost yet; retrying", extra={"bot": bot}, exc_info=True
                )
                await asyncio.sleep(5)

    async def on_post(self, msg: Incoming) -> None:
        loaded = self.agents[msg.bot]
        user = await self.chat.user(msg.bot, msg.user_id)
        if user.get("is_bot"):
            return  # bots never start runs (D15)
        reply_to = msg.reply_to()
        event = Event(
            source="mattermost",
            kind="message",
            # Per agent: one post that mentions two agents starts a run for each.
            dedup_key=f"mattermost:post:{msg.post_id}:{loaded.team}/{loaded.agent}",
            occurred_at=msg.occurred_at,
            agent=loaded.agent,
            team=loaded.team,
            requester=user["username"],
            reply_to=reply_to,
            payload=MessagePayload(text=msg.text),
        )
        try:
            outcome = await submit(
                self.pool, event, config_dir=self.settings.config_dir, catalog=self.catalog
            )
        except IntakeError as e:
            await self.chat.post(reply_to, NOT_STARTED.format(reason=e))
            return
        if outcome == "started":  # M35: picked up, before any work starts
            await self.chat.react(reply_to, EYES)
            log.info("run started from Mattermost", extra={"bot": msg.bot, "post": msg.post_id})

    async def on_action(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """An approval button's callback: the answer as an event, and the card's update."""
        action = (
            verify_action(self.actions_key, body.get("context") or {}) if self.actions_key else None
        )
        if action is None or action.bot not in self.agents:
            return {"ephemeral_text": BAD_BUTTON}
        loaded = self.agents[action.bot]
        user_id = body.get("user_id")
        if not isinstance(user_id, str) or not user_id:
            return {"ephemeral_text": BAD_BUTTON}
        try:
            clicker = (await self.chat.user(action.bot, user_id))["username"]
        except httpx.HTTPError:
            log.warning("couldn't look the clicker up", exc_info=True)
            return {"ephemeral_text": "I couldn't take that answer; please try again."}
        event = Event(
            source="mattermost",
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
        outcome = await submit(
            self.pool, event, config_dir=self.settings.config_dir, catalog=self.catalog
        )
        if outcome != "answered":
            return {"ephemeral_text": NOT_YOURS}
        verdict = f"{'Approved' if action.approved else 'Declined'} by @{clicker}"
        post_id = str(body.get("post_id"))
        return {"update": await self.chat.card_answered(action.bot, post_id, verdict)}
