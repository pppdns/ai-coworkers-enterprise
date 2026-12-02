"""A run's answer in a channel rather than a thread, such as a schedule's (F41): one new post,
which a retry after a crash finds by the run's ID instead of posting again (M14)."""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx
import pytest

from coworkers_platform.connectors.mattermost import MattermostChat


class FakeMattermost:
    """The posts Mattermost holds, and the requests it got."""

    def __init__(self) -> None:
        self.posts: dict[str, dict[str, Any]] = {}
        self.requests: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v4")
        self.requests.append(f"{request.method} {path}")
        if request.method == "GET" and path == "/teams/name/acme/channels/name/team-it":
            return httpx.Response(200, json={"id": "ch1", "type": "O"})
        if request.method == "GET" and path == "/teams/name/acme/channels/name/town-square":
            return httpx.Response(200, json={"id": "ch2", "type": "O"})  # public, bot not in it
        if request.method == "GET" and path == "/channels/ch1/members/me":
            return httpx.Response(200, json={"channel_id": "ch1"})
        if request.method == "GET" and path == "/channels/ch1/posts":
            return httpx.Response(200, json={"order": list(self.posts), "posts": self.posts})
        if request.method == "POST" and path == "/posts":
            body = json.loads(request.content)
            assert "root_id" not in body  # a new post, not a reply in a thread
            post = {"id": f"p{len(self.posts) + 1}"} | body
            self.posts[post["id"]] = post
            return httpx.Response(201, json=post)
        return httpx.Response(404)


async def test_a_channels_answer_is_posted_once_per_run() -> None:
    tool = FakeMattermost()
    chat = MattermostChat(
        "http://mm",
        {"standup-it": "token"},
        actions_url=None,
        actions_key=None,
        team="acme",
        transport=httpx.MockTransport(tool),
    )
    with pytest.raises(LookupError, match="isn't in"):  # it couldn't post there
        await chat.channel("standup-it", "town-square")
    reply_to = await chat.channel("standup-it", "team-it")
    run, other = uuid.uuid7(), uuid.uuid7()
    await chat.progress(reply_to, run, "searching tickets")  # no thread to keep steps in
    for _ in range(2):  # the second, as after a crash before the job finished
        await chat.post_reply(reply_to, run, "The digest.", private=False)
    await chat.post_reply(reply_to, other, "Another run's digest.", private=False)
    failed = uuid.uuid7()
    for _ in range(2):
        await chat.post_failure(reply_to, failed, "the tool was down")
    await chat.aclose()
    assert [p["message"][:12] for p in tool.posts.values()] == [
        "The digest.",
        "Another run'",
        "I couldn't f",
    ]
    assert not any("/reactions" in r for r in tool.requests)  # no request post to mark
