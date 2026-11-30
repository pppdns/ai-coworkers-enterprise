"""Mattermost intake (M19, MS3): each bot's WebSocket, and which posts start a run.

A post starts a run when a person, not a bot or an integration, mentions the bot in a
channel it's in, or writes to it in a DM. The bot sees only the channels it was added to
(H3). Events missed while the connection is down are dropped (S15); the connection comes back
on its own.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import websockets
from websockets.asyncio.client import connect

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Incoming:
    """A post addressed to a bot."""

    bot: str
    post_id: str
    channel_id: str
    channel_type: str  # O public, P private, D direct, G group
    root_id: str  # the thread: the post's root, or the post itself
    user_id: str
    text: str
    occurred_at: datetime

    def reply_to(self) -> dict[str, Any]:
        """Where the answer goes; only the chat adapter reads it (ARCHITECTURE.md#events)."""
        return {
            "bot": self.bot,
            "channel_id": self.channel_id,
            "channel_type": self.channel_type,
            "root_id": self.root_id,
            "post_id": self.post_id,
            "user_id": self.user_id,
        }


def incoming(event: dict[str, Any], bot: str, bot_id: str) -> Incoming | None:
    """The post in a WebSocket event, if it's addressed to this bot; else ``None``."""
    if event.get("event") != "posted":
        return None
    data = event.get("data") or {}
    try:
        post = json.loads(data["post"])
    except KeyError, TypeError, ValueError:
        return None
    props = post.get("props") or {}
    if (
        post.get("user_id") == bot_id  # its own posts
        or post.get("type")  # system messages: joins, header changes
        or props.get("from_bot") == "true"  # other bots, and integrations posting as one
        or props.get("from_webhook") == "true"
    ):
        return None
    channel_type = data.get("channel_type", "")
    try:
        mentions = json.loads(data.get("mentions") or "[]")
    except ValueError:
        mentions = []
    if channel_type != "D" and bot_id not in mentions:
        return None
    text = re.sub(rf"@{re.escape(bot)}\b", "", post.get("message", "")).strip()
    if not text:
        return None
    return Incoming(
        bot=bot,
        post_id=post["id"],
        channel_id=post["channel_id"],
        channel_type=channel_type,
        root_id=post.get("root_id") or post["id"],
        user_id=post["user_id"],
        text=text,
        occurred_at=datetime.fromtimestamp(post.get("create_at", 0) / 1000, UTC),
    )


Handler = Callable[[Incoming], Awaitable[None]]


async def listen(base_url: str, bot: str, bot_id: str, token: str, handle: Handler) -> None:
    """Hand each post addressed to ``bot`` to ``handle``, until cancelled. A handler's error
    is logged and the next post is read; a dropped connection is opened again."""
    url = re.sub(r"^http", "ws", base_url.rstrip("/")) + "/api/v4/websocket"
    headers = {"Authorization": f"Bearer {token}"}
    async for ws in connect(url, additional_headers=headers, open_timeout=20):
        log.info("listening to Mattermost", extra={"bot": bot})
        try:
            async for raw in ws:
                try:
                    found = incoming(json.loads(raw), bot, bot_id)
                except ValueError:
                    continue
                if found is None:
                    continue
                try:
                    await handle(found)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("couldn't take a Mattermost post", extra={"bot": bot})
        except websockets.ConnectionClosed:
            log.warning("Mattermost closed the connection; reconnecting", extra={"bot": bot})
            continue
