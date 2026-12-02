"""The Mattermost adapter (MS3, R10): the chat interface on Mattermost. Intake through each
bot's WebSocket; posts, reactions, progress and approval cards as each agent's own bot (H3,
AQ11). Its credentials are in the secrets store, put there by the bootstrap (M12).

``reply_to``, set at intake, says where a request came from: the bot, the channel and its
type, the thread's root post, the request's post and the requester's Mattermost user ID.
Replies go in the thread, or to the requester's DM with the bot when they used a source not
everyone in the channel may read (H8, M23). A run nobody asked in a thread, such as a schedule's
(F41), has a channel's ``reply_to`` (``channel``): its answer is a new post there, and a retry
after a crash finds it by the run's ID in its props rather than posting it again.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Mapping
from typing import Any

import httpx
from psycopg import AsyncConnection

from coworkers_platform.chat import (
    SOURCE_NOTE,
    Action,
    ChatUnavailable,
    Click,
    Handler,
    PendingCall,
    ReplyTo,
    ThreadPost,
    sign_action,
    verify_action,
)
from coworkers_platform.connectors.base import Setup
from coworkers_platform.connectors.mattermost.config import MattermostSettings
from coworkers_platform.connectors.mattermost.websocket import listen
from coworkers_platform.management import SpecError, list_specs
from coworkers_platform.secrets import SecretsStore

log = logging.getLogger(__name__)

ACTIONS_KEY_SECRET = "mattermost.actions_key"  # noqa: S105 - the name; the bootstrap makes it

# Post props that mark the platform's own posts; the thread memory keeps only its replies.
KIND, RUN = "coworkers_kind", "coworkers_run"
EYES, WAITING, DONE, FAILED = "eyes", "hourglass", "white_check_mark", "x"


def bot_secret(username: str) -> str:
    """The secrets-store name of a bot's access token."""
    return f"mattermost.bot.{username}"


def with_source_note(text: str, channel_type: str | None, restricted: bool) -> str:
    """An answer goes where it was asked (D27); one built on a restricted source (S22) says so
    at the end, except in the requester's own DM with the bot, where no one else reads it."""
    if not restricted or channel_type == "D":
        return text
    return f"{text}\n\n{SOURCE_NOTE}"


def _card_text(call: PendingCall) -> str:
    args = json.dumps(call.args, indent=2, ensure_ascii=False)
    return f"**{call.tool}** with:\n```json\n{args}\n```"


class MattermostChat:
    """The chat interface on Mattermost's REST API, one client per bot."""

    name = "mattermost"

    def __init__(
        self,
        base_url: str,
        tokens: Mapping[str, str],
        *,
        actions_url: str | None,
        actions_key: str | None,
        public_url: str | None = None,
        team: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """``tokens``: bot username → its access token; ``team``, the Mattermost team whose
        channels ``channel`` finds by name."""
        self._team = team
        self._url = base_url
        self._base = base_url.rstrip("/") + "/api/v4"
        self._public = (public_url or base_url).rstrip("/")
        self._actions_url, self._actions_key = actions_url, actions_key
        self._clients = {
            bot: httpx.AsyncClient(
                base_url=self._base,
                headers={"Authorization": f"Bearer {token}"},
                timeout=20,
                transport=transport,
            )
            for bot, token in tokens.items()
        }
        self._tokens = dict(tokens)
        self._ids: dict[str, str] = {}  # bot → its user ID
        self._progress: dict[uuid.UUID, str] = {}  # run → its progress post, until it settles
        # One step's tool calls run at once: one lock per run keeps them to one progress post.
        self._locks: dict[uuid.UUID, asyncio.Lock] = {}

    @property
    def bots(self) -> list[str]:
        return sorted(self._clients)

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()

    def _client(self, reply_to: ReplyTo) -> httpx.AsyncClient:
        bot = (reply_to or {}).get("bot")
        if bot not in self._clients:
            raise LookupError(f"no token for the bot {bot!r}; the bootstrap makes it")
        return self._clients[bot]

    async def _call(self, client: httpx.AsyncClient, method: str, path: str, **kw: Any) -> Any:
        resp = await client.request(method, path, **kw)
        resp.raise_for_status()
        return resp.json() if resp.content else None

    async def bot_id(self, bot: str) -> str:
        if bot not in self._ids:
            me = await self._call(self._client({"bot": bot}), "GET", "/users/me")
            self._ids[bot] = me["id"]
        return self._ids[bot]

    async def user(self, bot: str, user_id: str) -> dict[str, Any]:
        return await self._call(self._client({"bot": bot}), "GET", f"/users/{user_id}")

    # Intake.

    async def listen(self, bot: str, handle: Handler) -> None:
        while True:  # Mattermost may not be up yet: keep trying
            try:
                bot_id = await self.bot_id(bot)
                await listen(self._url, bot, bot_id, self._tokens[bot], handle)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning(
                    "can't listen to Mattermost yet; retrying", extra={"bot": bot}, exc_info=True
                )
                await asyncio.sleep(5)

    async def requester(self, bot: str, user_id: str) -> str | None:
        try:
            user = await self.user(bot, user_id)
        except (httpx.HTTPError, LookupError) as e:  # LookupError: no token for the bot
            raise ChatUnavailable(f"couldn't look the user up: {e}") from e
        return None if user.get("is_bot") else user["username"]

    async def acknowledge(self, reply_to: ReplyTo) -> None:
        await self._mark(reply_to, EYES)

    async def notice(self, reply_to: ReplyTo, text: str) -> None:
        await self.post(reply_to, text)

    async def channel(self, bot: str, name: str) -> ReplyTo:
        if not self._team:
            raise LookupError("COWORKERS_MATTERMOST__TEAM names the team the channel is in")
        resp = await self._client({"bot": bot}).get(
            f"/teams/name/{self._team}/channels/name/{name}"
        )
        if resp.status_code in (403, 404):  # a private channel the bot isn't in looks missing
            raise LookupError(f"the bot {bot} can't see a channel {name} in {self._team}")
        resp.raise_for_status()
        found = resp.json()
        # A public channel resolves by name for anyone in the team, but only a member posts.
        member = await self._client({"bot": bot}).get(f"/channels/{found['id']}/members/me")
        if member.status_code in (403, 404):
            raise LookupError(
                f"the bot {bot} isn't in the channel {name}: add it with "
                "COWORKERS_MATTERMOST__BOT_CHANNELS"
            )
        member.raise_for_status()
        return {
            "bot": bot,
            "channel": name,
            "channel_id": found["id"],
            "channel_type": found["type"],
        }

    def parse_action(self, body: Mapping[str, Any]) -> Click | None:
        if not self._actions_key:
            return None
        action = verify_action(self._actions_key, body.get("context") or {})
        user_id = body.get("user_id")
        if action is None or not isinstance(user_id, str) or not user_id:
            return None
        post_id = body.get("post_id")
        return Click(action, user_id, post_id if isinstance(post_id, str) else None)

    async def answered(self, click: Click, verdict: str) -> dict[str, Any]:
        if click.card is None:
            return {"ephemeral_text": verdict}
        return {"update": await self.card_answered(click.action.bot, click.card, verdict)}

    def refused(self, text: str) -> dict[str, Any]:
        return {"ephemeral_text": text}

    def permalink(self, post_id: str) -> str:
        return f"{self._public}/_redirect/pl/{post_id}"

    def thread_id(self, reply_to: ReplyTo) -> str | None:
        return (reply_to or {}).get("root_id") or None

    def link(self, reply_to: ReplyTo) -> str | None:
        root = self.thread_id(reply_to)
        return self.permalink(root) if root else None

    # Reactions (M35) on the request's post.

    async def react(self, reply_to: ReplyTo, emoji: str) -> None:
        assert reply_to is not None
        bot_id = await self.bot_id(reply_to["bot"])
        body = {"user_id": bot_id, "post_id": reply_to["post_id"], "emoji_name": emoji}
        await self._call(self._client(reply_to), "POST", "/reactions", json=body)

    async def _mark(self, reply_to: ReplyTo, add: str, remove: str | None = None) -> None:
        """Reactions after a post, best effort: a failed one mustn't make the worker retry,
        which would post the reply again. None without a request's post (a schedule's run)."""
        if not (reply_to or {}).get("post_id"):
            return
        try:
            if remove:
                await self.unreact(reply_to, remove)
            await self.react(reply_to, add)
        except httpx.HTTPError:
            log.warning("couldn't update the reactions", exc_info=True)

    async def unreact(self, reply_to: ReplyTo, emoji: str) -> None:
        assert reply_to is not None
        bot_id = await self.bot_id(reply_to["bot"])
        path = f"/users/{bot_id}/posts/{reply_to['post_id']}/reactions/{emoji}"
        resp = await self._client(reply_to).delete(path)
        if resp.status_code not in (200, 404):  # gone already is fine
            resp.raise_for_status()

    # Posting.

    async def post(
        self,
        reply_to: ReplyTo,
        message: str,
        *,
        props: dict[str, Any] | None = None,
        channel_id: str | None = None,
        root_id: str | None = "thread",
    ) -> str:
        """Post as the bot, in the request's thread unless told otherwise; returns its ID."""
        assert reply_to is not None
        body: dict[str, Any] = {
            "channel_id": channel_id or reply_to["channel_id"],
            "message": message,
            "props": props or {},
        }
        if root_id == "thread":
            root_id = reply_to.get("root_id")
        if root_id:
            body["root_id"] = root_id
        created = await self._call(self._client(reply_to), "POST", "/posts", json=body)
        return created["id"]

    # The chat interface.

    async def thread(self, reply_to: ReplyTo) -> list[ThreadPost]:
        if not reply_to or reply_to.get("root_id") == reply_to.get("post_id"):
            return []  # the request starts its thread
        client = self._client(reply_to)
        found = await self._call(client, "GET", f"/posts/{reply_to['root_id']}/thread")
        posts = sorted(found["posts"].values(), key=lambda p: p["create_at"])
        request = found["posts"].get(reply_to["post_id"])
        before = request["create_at"] if request else float("inf")
        earlier = [
            p
            for p in posts
            if p["create_at"] < before
            and (p.get("props") or {}).get(KIND) in (None, "reply")  # no progress, cards, notes
            and not p.get("type")
        ]
        ids = sorted({p["user_id"] for p in earlier})
        users = await self._call(client, "POST", "/users/ids", json=ids) if ids else []
        names = {u["id"]: u["username"] for u in users}
        bot_id = await self.bot_id(reply_to["bot"])
        return [
            ThreadPost(names.get(p["user_id"], "someone"), p["message"], p["user_id"] == bot_id)
            for p in earlier
        ]

    async def progress(self, reply_to: ReplyTo, run_id: uuid.UUID, step: str) -> None:
        if not reply_to or not reply_to.get("root_id"):
            return  # a channel's run (a schedule's) has no thread to keep it in
        client = self._client(reply_to)
        line = f"- {step}"
        async with self._locks.setdefault(run_id, asyncio.Lock()):
            post_id = self._progress.get(run_id)
            if post_id is None:
                post_id = await self._find_progress(reply_to, run_id)
            if post_id is None:
                message = f"Working on it:\n{line}"
                props = {KIND: "progress", RUN: str(run_id)}
                self._progress[run_id] = await self.post(reply_to, message, props=props)
                return
            current = await self._call(client, "GET", f"/posts/{post_id}")
            patch = {"message": f"{current['message']}\n{line}"}
            await self._call(client, "PUT", f"/posts/{post_id}/patch", json=patch)
            self._progress[run_id] = post_id

    def _settled(self, run_id: uuid.UUID) -> None:
        self._progress.pop(run_id, None)
        self._locks.pop(run_id, None)

    async def _find_progress(self, reply_to: ReplyTo, run_id: uuid.UUID) -> str | None:
        """The run's progress post after a restart, by its props."""
        assert reply_to is not None
        found = await self._call(
            self._client(reply_to), "GET", f"/posts/{reply_to['root_id']}/thread"
        )
        for post in found["posts"].values():
            props = post.get("props") or {}
            if props.get(KIND) == "progress" and props.get(RUN) == str(run_id):
                return post["id"]
        return None

    async def post_reply(
        self, reply_to: ReplyTo, run_id: uuid.UUID, text: str, *, private: bool
    ) -> None:
        if not reply_to:
            log.info("a run with nowhere to reply", extra={"run_id": str(run_id)})
            return
        props = {KIND: "reply", RUN: str(run_id)}
        message = with_source_note(text, reply_to.get("channel_type"), private)
        if reply_to.get("root_id") or not await self._replied(reply_to, run_id):
            await self.post(reply_to, message, props=props)
        self._settled(run_id)
        await self._mark(reply_to, DONE, remove=WAITING)

    async def _replied(self, reply_to: ReplyTo, run_id: uuid.UUID, kind: str = "reply") -> bool:
        """Whether the run's answer (or failure) is already among the channel's latest 200
        posts: posted before a crash that kept the job from finishing (M14)."""
        assert reply_to is not None
        found = await self._call(
            self._client(reply_to),
            "GET",
            f"/channels/{reply_to['channel_id']}/posts",
            params={"per_page": 200},
        )
        return any(
            (p.get("props") or {}).get(KIND) == kind
            and (p.get("props") or {}).get(RUN) == str(run_id)
            for p in (found.get("posts") or {}).values()
        )

    async def post_approval_request(
        self, reply_to: ReplyTo, run_id: uuid.UUID, calls: list[PendingCall], *, private: bool
    ) -> None:
        if not reply_to:
            return
        if not (self._actions_url and self._actions_key):
            raise LookupError("approval buttons need COWORKERS_MATTERMOST__ACTIONS_URL and its key")
        for call in calls:
            buttons = []
            for approved, name, style in (
                (True, "Approve", "primary"),
                (False, "Decline", "danger"),
            ):
                action = Action(reply_to["bot"], run_id, call.tool_call_id, approved)
                buttons.append(
                    {
                        "id": "approve" if approved else "decline",
                        "name": name,
                        "style": style,
                        "integration": {
                            "url": self._actions_url,
                            "context": sign_action(self._actions_key, action),
                        },
                    }
                )
            attachment = {
                "fallback": f"Approve {call.tool}?",
                "title": "May I go ahead?",
                "text": _card_text(call),
                "footer": f"Only the person who asked can answer. Run {run_id}",
                "actions": buttons,
            }
            props = {KIND: "approval", RUN: str(run_id), "attachments": [attachment]}
            await self.post(reply_to, "", props=props)  # in the thread too (D27)
        await self._mark(reply_to, WAITING)

    async def post_failure(self, reply_to: ReplyTo, run_id: uuid.UUID, reason: str) -> None:
        if not reply_to:
            return
        again = (
            "Try again in a new message; if it keeps failing, give"
            if reply_to.get("root_id")
            else "If it keeps failing, give"  # a schedule's: nobody asked, so nobody retries
        )
        message = (
            f"I couldn't finish this: {reason}\n\nRun `{run_id}`. {again} the platform team "
            "the run ID."
        )
        if reply_to.get("root_id") or not await self._replied(reply_to, run_id, "failure"):
            await self.post(reply_to, message, props={KIND: "failure", RUN: str(run_id)})
        self._settled(run_id)
        await self._mark(reply_to, FAILED, remove=WAITING)

    async def card_answered(self, bot: str, post_id: str, verdict: str) -> dict[str, Any]:
        """The card after an answer, for the button's response: its text, the verdict, no
        buttons, so nobody answers twice."""
        post = await self._call(self._client({"bot": bot}), "GET", f"/posts/{post_id}")
        props = dict(post.get("props") or {})
        attachments = [
            {k: v for k, v in a.items() if k != "actions"} | {"title": verdict}
            for a in props.get("attachments", [])
        ]
        return {"message": post.get("message", ""), "props": props | {"attachments": attachments}}


async def load_mattermost(
    conn: AsyncConnection, store: SecretsStore, cfg: MattermostSettings, setup: Setup
) -> MattermostChat:
    """The adapter with every agent's bot token on file, from the secrets store. Agents that
    are off keep theirs, so a run they still have can post its failure; the api listens only
    for agents that are on. A bot without a token is left out, so its agent isn't reachable."""
    tokens: dict[str, str] = {}
    try:
        specs = list_specs(setup.settings.config_dir, setup.catalog)
    except SpecError:
        log.exception("the agent specs don't load; no bots")
        specs = []
    for loaded in specs:
        token = await store.get(conn, bot_secret(loaded.bot), kind="api_key")
        if token is None and loaded.off is not None:
            continue  # an agent that's off never got a bot: nothing to say
        if token is None:
            log.warning("no token for a bot; the bootstrap makes it", extra={"bot": loaded.bot})
        else:
            tokens[loaded.bot] = token
    log.info("Mattermost bots ready", extra={"bots": sorted(tokens)})
    return MattermostChat(
        cfg.base_url,
        tokens,
        actions_url=cfg.actions_url,
        actions_key=await store.get(conn, ACTIONS_KEY_SECRET, kind="secret"),
        public_url=cfg.public_url,
        team=cfg.team,
    )
