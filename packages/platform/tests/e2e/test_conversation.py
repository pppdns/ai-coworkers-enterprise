"""End to end through the real Mattermost and Redmine, with a scripted model (MS3 done-when):
a question, an approval, an answer from a restricted source in the thread with its note (D27),
and the permission canaries (M38): a phrase planted in a private ticket never reaches anyone
who couldn't read the ticket themselves, nor anyone else's view of the run."""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from typing import Any

import pytest
from e2e.conftest import BOT, MEMBER, OUTSIDER, Platform, answer, call_then_answer
from e2e.driver import Person, wait_for

from coworkers_platform.chat import SOURCE_NOTE
from coworkers_platform.rundata import audit_view

pytestmark = [pytest.mark.mattermost, pytest.mark.asyncio(loop_scope="session")]


def _kind(post: dict[str, Any]) -> str | None:
    return (post.get("props") or {}).get("coworkers_kind")


async def _bot_post(
    p: Platform, who: Person, root_id: str, kind: str, after: int = 0
) -> dict | None:
    for post in await who.thread(root_id):
        if post["user_id"] == p.bot_id and _kind(post) == kind and post["create_at"] > after:
            return post
    return None


async def _ticket(p: Platform, subject: str, description: str) -> int:
    """A ticket in the private project platform-tests, filed as the member."""
    resp = await p.redmine.post(
        "/issues.json",
        headers={"X-Redmine-Switch-User": MEMBER},
        json={
            "issue": {
                "project_id": "platform-tests",
                "subject": subject,
                "description": description,
            }
        },
    )
    resp.raise_for_status()
    return resp.json()["issue"]["id"]


async def test_a_question_gets_a_threaded_answer_with_the_thread_as_memory(
    platform: Platform,
) -> None:
    p = platform
    p.director.script = call_then_answer(
        "redmine_search_issues",
        {"query": "a", "project": "it", "limit": 2},  # it is public: the answer may stay here
        lambda result: f"Found these: {result[:300]}",
    )
    question = await p.member.post(p.channel_id, f"@{BOT} any open tickets in IT?")
    reply = await wait_for(lambda: _bot_post(p, p.member, question["id"], "reply"), "the reply")
    assert reply["message"].startswith("Found these:")
    assert reply["root_id"] == question["id"]  # in the thread, not the channel
    assert await wait_for(
        lambda: _has(p.member, question["id"], {"eyes", "white_check_mark"}), "the reactions"
    )
    progress = await _bot_post(p, p.member, question["id"], "progress")
    assert progress is not None and "redmine.search_issues" in progress["message"]

    # A follow-up in the thread: the earlier posts reach the model (M20).
    p.director.script = answer("The second one is the older ticket.")
    seen = len(p.director.prompts)
    follow_up = await p.member.post(
        p.channel_id, f"@{BOT} and the second one?", root_id=question["id"]
    )
    await wait_for(
        lambda: _bot_post(p, p.member, question["id"], "reply", after=follow_up["create_at"]),
        "the follow-up's reply",
    )
    prompt = p.director.prompts[seen]
    assert "any open tickets in IT?" in prompt
    assert "Found these:" in prompt and "(you)" in prompt  # its own earlier answer
    # The request comes last; the thread's link, for what the agent files about it (UC6), is in
    # the instructions, where it isn't taken for a link the person gave (R14a).
    assert prompt.endswith("asks:\n\nand the second one?")
    assert _link(question["id"]) in (p.director.instructions[seen] or "")

    # A DM needs no mention, and the answer stays in the DM.
    p.director.script = answer("Hi there.")
    dm = await p.member.dm_with(p.bot_id)
    hello = await p.member.post(dm, "hello there")
    reply = await wait_for(lambda: _bot_post(p, p.member, hello["id"], "reply"), "the DM reply")
    assert (reply["channel_id"], reply["message"]) == (dm, "Hi there.")


async def _has(who: Person, post_id: str, emoji: set[str]) -> bool:
    return emoji <= await who.reactions(post_id)


async def test_a_hard_write_waits_for_the_requesters_approval(platform: Platform) -> None:
    p = platform
    issue = await _ticket(p, f"E2E approval {uuid.uuid4().hex[:8]}", "Filed by a test.")
    p.director.script = call_then_answer(
        "redmine_close_issue",
        {"issue_id": issue, "comment": "Closed by the e2e test."},
        lambda result: f"Done: {result[:200]}",
    )
    question = await p.member.post(p.channel_id, f"@{BOT} please close #{issue}")
    card = await wait_for(lambda: _bot_post(p, p.member, question["id"], "approval"), "the card")
    [attachment] = card["props"]["attachments"]
    assert "redmine.close_issue" in attachment["text"] and str(issue) in attachment["text"]
    assert await wait_for(lambda: _has(p.member, question["id"], {"hourglass"}), "the hourglass")

    # Someone else's click changes nothing (S13).
    await p.outsider.click(card["id"], "approve")
    await asyncio.sleep(2)  # let the click's callback land
    assert await _status(p, issue) != "Closed"
    still = await _bot_post(p, p.member, question["id"], "approval")
    assert still is not None and still["props"]["attachments"][0].get("actions")

    await p.member.click(card["id"], "approve")
    # The closed ticket is in a private project: the answer stays in the thread, with the note.
    reply = await wait_for(lambda: _bot_post(p, p.member, question["id"], "reply"), "the answer")
    assert SOURCE_NOTE in reply["message"]
    assert await wait_for(lambda: _status_is(p, issue, "Closed"), "the ticket to close")
    answered = await _bot_post(p, p.member, question["id"], "approval")
    assert answered is not None
    [attachment] = answered["props"]["attachments"]
    assert attachment["title"] == f"Approved by @{MEMBER}" and not attachment.get("actions")
    assert await wait_for(lambda: _has(p.member, question["id"], {"white_check_mark"}), "the check")
    assert "hourglass" not in await p.member.reactions(question["id"])


async def _status(p: Platform, issue: int) -> str:
    resp = await p.redmine.get(f"/issues/{issue}.json")
    resp.raise_for_status()
    return resp.json()["issue"]["status"]["name"]


async def _status_is(p: Platform, issue: int, status: str) -> bool:
    return await _status(p, issue) == status


async def test_a_restricted_answer_is_noted_and_canaries_stay_with_who_may_read_them(
    platform: Platform,
) -> None:
    p = platform
    canary = f"CANARY-{uuid.uuid4().hex}"
    issue = await _ticket(p, "E2E canary", f"Only platform-tests members may read: {canary}")
    p.director.script = call_then_answer(
        "redmine_get_issue", {"issue_id": issue}, lambda result: f"It says: {result}"
    )
    since = int(time.time() * 1000) - 1000

    # The member may read it: they asked here, so the answer is here, saying its source is restricted.
    asked = await p.member.post(p.channel_id, f"@{BOT} what does #{issue} say?")
    reply = await wait_for(
        lambda: _bot_post(p, p.member, asked["id"], "reply"), "the member's answer"
    )
    assert canary in reply["message"] and SOURCE_NOTE in reply["message"]

    # The outsider may not: Redmine refuses them, and their own run never learns the phrase.
    asked_by_outsider = await p.outsider.post(p.channel_id, f"@{BOT} what does #{issue} say?")
    answer = await wait_for(
        lambda: _bot_post(p, p.outsider, asked_by_outsider["id"], "reply"), "the outsider's reply"
    )
    assert canary not in answer["message"]
    assert not await _contains(p.outsider, await p.outsider.dm_with(p.bot_id), since, canary)

    # Nor through the run's data (M13): the member's run is theirs and the admins' alone, and
    # the outsider's run holds no trace of it.
    run_id = uuid.UUID(reply["props"]["coworkers_run"])
    outsider_run = uuid.UUID(answer["props"]["coworkers_run"])
    async with p.pool.connection() as conn:
        assert await audit_view(conn, run_id, OUTSIDER, admins=["admin"]) is None
        view = await audit_view(conn, run_id, MEMBER, admins=["admin"])
        outsider_view = await audit_view(conn, outsider_run, OUTSIDER, admins=["admin"])
    assert view is not None and canary in str([e.body for e in view.entries])
    assert outsider_view is not None and canary not in str([e.body for e in outsider_view.entries])


def _link(post_id: str) -> str:
    return f"{os.environ['COWORKERS_TEST_MATTERMOST_URL']}/_redirect/pl/{post_id}"


async def _contains(who: Person, channel_id: str, since: int, text: str) -> bool:
    return any(text in post["message"] for post in await who.channel_posts(channel_id, since))
