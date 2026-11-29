"""The Mattermost adapter (MS3): posts, reactions, progress and approval cards as each agent's
own bot (H3, AQ11). Its credentials are in the secrets store, put there by the bootstrap (M12).

``reply_to``, set at intake, says where a request came from: the bot, the channel and its
type, the thread's root post, the request's post and the requester's Mattermost user ID.
Replies go in the thread, or to the requester's DM with the bot when they used a source not
everyone in the channel may read (H8, M23).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpx
from psycopg import AsyncConnection

from foo_platform.chat.interface import PendingCall, ReplyTo, ThreadPost
from foo_platform.management import SpecError, list_specs
from foo_platform.secrets import SecretsStore
from foo_platform.settings import Settings

log = logging.getLogger(__name__)

ACTIONS_KEY_SECRET = "mattermost.actions_key"  # noqa: S105 - the name; the bootstrap makes it

PRIVATE_NOTE = "I sent you this privately because it uses a private source."
PRIVATE_CARD_NOTE = (
    "I need your approval for a step. I sent you the details privately because they come "
    "from a private source."
)
# Post props that mark the platform's own posts; the thread memory keeps only its replies.
KIND, RUN = "foo_kind", "foo_run"
EYES, WAITING, DONE, FAILED = "eyes", "hourglass", "white_check_mark", "x"


def bot_secret(username: str) -> str:
    """The secrets-store name of a bot's access token."""
    return f"mattermost.bot.{username}"


def goes_to_dm(channel_type: str | None, private: bool) -> bool:
    """The audience check (M23), coarse for this build (S22): an answer built on a restricted
    source goes only to the requester, unless it's already their DM with the bot."""
    return private and channel_type != "D"


@dataclass(frozen=True)
class Action:
    """What an approval button stands for (M10); signed, so a forged call is refused."""

    bot: str
    run_id: uuid.UUID
    tool_call_id: str
    approved: bool


def _mac(key: str, action: Action) -> str:
    plain = json.dumps(
        [action.bot, str(action.run_id), action.tool_call_id, action.approved],
        separators=(",", ":"),
    )
    return hmac.new(bytes.fromhex(key), plain.encode(), hashlib.sha256).hexdigest()


def sign_action(key: str, action: Action) -> dict[str, Any]:
    """The button's context, which Mattermost keeps server-side and sends back on a click."""
    return {
        "bot": action.bot,
        "run_id": str(action.run_id),
        "tool_call_id": action.tool_call_id,
        "approved": action.approved,
        "sig": _mac(key, action),
    }


def verify_action(key: str, context: Mapping[str, Any]) -> Action | None:
    try:
        action = Action(
            bot=str(context["bot"]),
            run_id=uuid.UUID(str(context["run_id"])),
            tool_call_id=str(context["tool_call_id"]),
            approved=context["approved"] is True,
        )
        sig = str(context["sig"])
    except KeyError, ValueError, TypeError:
        return None
    return action if hmac.compare_digest(sig, _mac(key, action)) else None


def _card_text(call: PendingCall) -> str:
    args = json.dumps(call.args, indent=2, ensure_ascii=False)
    return f"**{call.tool}** with:\n```json\n{args}\n```"


class MattermostChat:
    """The chat interface on Mattermost's REST API, one client per bot."""

    def __init__(
        self,
        base_url: str,
        tokens: Mapping[str, str],
        *,
        actions_url: str | None,
        actions_key: str | None,
        public_url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """``tokens``: bot username → its access token."""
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

    def token(self, bot: str) -> str:
        return self._tokens[bot]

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

    def permalink(self, post_id: str) -> str:
        return f"{self._public}/_redirect/pl/{post_id}"

    # Reactions (M35) on the request's post.

    async def react(self, reply_to: ReplyTo, emoji: str) -> None:
        assert reply_to is not None
        bot_id = await self.bot_id(reply_to["bot"])
        body = {"user_id": bot_id, "post_id": reply_to["post_id"], "emoji_name": emoji}
        await self._call(self._client(reply_to), "POST", "/reactions", json=body)

    async def _mark(self, reply_to: ReplyTo, add: str, remove: str | None = None) -> None:
        """Reactions after a post, best effort: a failed one mustn't make the worker retry,
        which would post the reply again."""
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
            root_id = reply_to["root_id"]
        if root_id:
            body["root_id"] = root_id
        created = await self._call(self._client(reply_to), "POST", "/posts", json=body)
        return created["id"]

    async def _dm_channel(self, reply_to: ReplyTo) -> str:
        assert reply_to is not None
        bot_id = await self.bot_id(reply_to["bot"])
        channel = await self._call(
            self._client(reply_to), "POST", "/channels/direct", json=[bot_id, reply_to["user_id"]]
        )
        return channel["id"]

    async def _deliver(
        self, reply_to: ReplyTo, message: str, props: dict[str, Any], *, private: bool, note: str
    ) -> None:
        assert reply_to is not None
        if not goes_to_dm(reply_to.get("channel_type"), private):
            await self.post(reply_to, message, props=props)
            return
        dm = await self._dm_channel(reply_to)
        about = f"About [your request]({self.permalink(reply_to['post_id'])}):\n\n"
        await self.post(reply_to, about + message, props=props, channel_id=dm, root_id=None)
        try:  # the answer is out; a lost note mustn't make a retry send it twice
            await self.post(reply_to, note, props={KIND: "note", RUN: props.get(RUN)})
        except httpx.HTTPError:
            log.warning("couldn't post the private-answer note", exc_info=True)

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
        if not reply_to:
            return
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
        await self._deliver(reply_to, text, props, private=private, note=PRIVATE_NOTE)
        self._settled(run_id)
        await self._mark(reply_to, DONE, remove=WAITING)

    async def post_approval_request(
        self, reply_to: ReplyTo, run_id: uuid.UUID, calls: list[PendingCall], *, private: bool
    ) -> None:
        if not reply_to:
            return
        if not (self._actions_url and self._actions_key):
            raise LookupError("approval buttons need FOO_MATTERMOST_ACTIONS_URL and its key")
        for i, call in enumerate(calls):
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
            note = PRIVATE_CARD_NOTE if i == 0 else ""
            if note or not goes_to_dm(reply_to.get("channel_type"), private):
                await self._deliver(reply_to, "", props, private=private, note=note)
            else:  # later cards of the same pause: one note in the thread is enough
                dm = await self._dm_channel(reply_to)
                await self.post(reply_to, "", props=props, channel_id=dm, root_id=None)
        await self._mark(reply_to, WAITING)

    async def post_failure(self, reply_to: ReplyTo, run_id: uuid.UUID, reason: str) -> None:
        if not reply_to:
            return
        message = (
            f"I couldn't finish this: {reason}\n\nRun `{run_id}`. Try again in a new message; "
            "if it keeps failing, give the platform team the run ID."
        )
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
    conn: AsyncConnection, store: SecretsStore, settings: Settings
) -> MattermostChat | None:
    """The adapter with every agent's bot token from the secrets store; ``None`` without
    Mattermost. A bot without a token is left out, so its agent isn't reachable."""
    if not settings.mattermost_url:
        return None
    tokens: dict[str, str] = {}
    try:
        specs = list_specs(settings.config_dir)
    except SpecError:
        log.exception("the agent specs don't load; no bots")
        specs = []
    for loaded in specs:
        token = await store.get(conn, bot_secret(loaded.bot), kind="api_key")
        if token is None:
            log.warning("no token for a bot; the bootstrap makes it", extra={"bot": loaded.bot})
        else:
            tokens[loaded.bot] = token
    log.info("Mattermost bots ready", extra={"bots": sorted(tokens)})
    return MattermostChat(
        settings.mattermost_url,
        tokens,
        actions_url=settings.mattermost_actions_url,
        actions_key=await store.get(conn, ACTIONS_KEY_SECRET, kind="secret"),
        public_url=settings.mattermost_public_url,
    )
