"""End to end through the real Mattermost and Redmine, with a scripted model (MS3 done-when):
a question, an approval and a DM fallback, and the permission canaries (M38): a phrase
planted in a private ticket never reaches anyone who couldn't read the ticket."""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any

import pytest
from e2e.conftest import BOT, Platform, answer, call_then_answer
from e2e.driver import Person, wait_for

from foo_platform.rundata import audit_view

pytestmark = [pytest.mark.mattermost, pytest.mark.asyncio(loop_scope="session")]


def _kind(post: dict[str, Any]) -> str | None:
    return (post.get("props") or {}).get("foo_kind")


async def _bot_post(
    p: Platform, who: Person, root_id: str, kind: str, after: int = 0
) -> dict | None:
    for post in await who.thread(root_id):
        if post["user_id"] == p.bot_id and _kind(post) == kind and post["create_at"] > after:
            return post
    return None


async def _ticket(p: Platform, subject: str, description: str) -> int:
    """A ticket in the private project platform-tests, filed as lena (a member)."""
    resp = await p.redmine.post(
        "/issues.json",
        headers={"X-Redmine-Switch-User": "lena.rossi"},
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
    question = await p.lena.post(p.channel_id, f"@{BOT} any open tickets in IT?")
    reply = await wait_for(lambda: _bot_post(p, p.lena, question["id"], "reply"), "the reply")
    assert reply["message"].startswith("Found these:")
    assert reply["root_id"] == question["id"]  # in the thread, not the channel
    assert await wait_for(
        lambda: _has(p.lena, question["id"], {"eyes", "white_check_mark"}), "the reactions"
    )
    progress = await _bot_post(p, p.lena, question["id"], "progress")
    assert progress is not None and "redmine.search_issues" in progress["message"]

    # A follow-up in the thread: the earlier posts reach the model (M20).
    p.director.script = answer("The second one is the older ticket.")
    seen = len(p.director.prompts)
    follow_up = await p.lena.post(
        p.channel_id, f"@{BOT} and the second one?", root_id=question["id"]
    )
    await wait_for(
        lambda: _bot_post(p, p.lena, question["id"], "reply", after=follow_up["create_at"]),
        "the follow-up's reply",
    )
    prompt = p.director.prompts[seen]
    assert "any open tickets in IT?" in prompt
    assert "Found these:" in prompt and "(you)" in prompt  # its own earlier answer
    assert prompt.rstrip().endswith("and the second one?")

    # A DM needs no mention, and the answer stays in the DM.
    p.director.script = answer("Hi Lena.")
    dm = await p.lena.dm_with(p.bot_id)
    hello = await p.lena.post(dm, "hello there")
    reply = await wait_for(lambda: _bot_post(p, p.lena, hello["id"], "reply"), "the DM reply")
    assert (reply["channel_id"], reply["message"]) == (dm, "Hi Lena.")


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
    question = await p.lena.post(p.channel_id, f"@{BOT} please close #{issue}")
    card = await wait_for(lambda: _bot_post(p, p.lena, question["id"], "approval"), "the card")
    [attachment] = card["props"]["attachments"]
    assert "redmine.close_issue" in attachment["text"] and str(issue) in attachment["text"]
    assert await wait_for(lambda: _has(p.lena, question["id"], {"hourglass"}), "the hourglass")

    # Someone else's click changes nothing (S13).
    await p.ada.click(card["id"], "approve")
    await asyncio.sleep(2)  # let the click's callback land
    assert await _status(p, issue) != "Closed"
    still = await _bot_post(p, p.lena, question["id"], "approval")
    assert still is not None and still["props"]["attachments"][0].get("actions")

    await p.lena.click(card["id"], "approve")
    # The closed ticket's result is from a private project, so the answer goes to her DM.
    await wait_for(lambda: _bot_post(p, p.lena, question["id"], "note"), "the private note")
    assert await wait_for(lambda: _status_is(p, issue, "Closed"), "the ticket to close")
    answered = await _bot_post(p, p.lena, question["id"], "approval")
    assert answered is not None
    [attachment] = answered["props"]["attachments"]
    assert attachment["title"] == "Approved by @lena.rossi" and not attachment.get("actions")
    assert await wait_for(lambda: _has(p.lena, question["id"], {"white_check_mark"}), "the check")
    assert "hourglass" not in await p.lena.reactions(question["id"])


async def _status(p: Platform, issue: int) -> str:
    resp = await p.redmine.get(f"/issues/{issue}.json")
    resp.raise_for_status()
    return resp.json()["issue"]["status"]["name"]


async def _status_is(p: Platform, issue: int, status: str) -> bool:
    return await _status(p, issue) == status


async def test_a_private_answer_goes_to_dm_and_canaries_stay_with_who_may_read_them(
    platform: Platform,
) -> None:
    p = platform
    canary = f"CANARY-{uuid.uuid4().hex}"
    issue = await _ticket(p, "E2E canary", f"Only platform-tests members may read: {canary}")
    p.director.script = call_then_answer(
        "redmine_get_issue", {"issue_id": issue}, lambda result: f"It says: {result}"
    )
    since = int(time.time() * 1000) - 1000

    # Lena may read it: the answer reaches her, privately; the thread only gets the note.
    asked = await p.lena.post(p.channel_id, f"@{BOT} what does #{issue} say?")
    note = await wait_for(lambda: _bot_post(p, p.lena, asked["id"], "note"), "the private note")
    assert canary not in note["message"] and "privately" in note["message"]
    lena_dm = await p.lena.dm_with(p.bot_id)
    assert await wait_for(lambda: _contains(p.lena, lena_dm, since, canary), "the DM answer")

    # Ada may not: Redmine refuses her, and the phrase reaches her nowhere.
    asked_by_ada = await p.ada.post(p.channel_id, f"@{BOT} what does #{issue} say?")
    reply = await wait_for(lambda: _bot_post(p, p.ada, asked_by_ada["id"], "reply"), "ada's reply")
    assert canary not in reply["message"]
    assert not await _contains(p.ada, p.channel_id, since, canary)  # the channel, threads too
    assert not await _contains(p.ada, await p.ada.dm_with(p.bot_id), since, canary)

    # Nor through the run's data (M13): Lena's run is hers and the admins' alone.
    run_id = uuid.UUID(note["props"]["foo_run"])
    async with p.pool.connection() as conn:
        assert await audit_view(conn, run_id, "ada.tanaka", admins=["admin"]) is None
        view = await audit_view(conn, run_id, "lena.rossi", admins=["admin"])
    assert view is not None and canary in str([e.body for e in view.entries])


async def _contains(who: Person, channel_id: str, since: int, text: str) -> bool:
    return any(text in post["message"] for post in await who.channel_posts(channel_id, since))
