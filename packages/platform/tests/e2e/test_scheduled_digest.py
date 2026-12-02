"""A schedule's slot end to end through the real Mattermost, with a scripted model (F41, R15
done-when): the slot's answer is one new post in its channel, by the agent's bot; another worker
ticking the same slot starts nothing; and a worker that crashed after posting, before its job
finished, doesn't post it again when the job is taken up anew (M14)."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from e2e.conftest import AGENT, TEAM, Platform, answer
from e2e.driver import wait_for

from coworkers_platform.triggers import Schedule, Scheduler

pytestmark = [pytest.mark.mattermost, pytest.mark.asyncio(loop_scope="session")]


async def test_a_slot_posts_its_answer_once_in_its_channel(platform: Platform) -> None:
    p = platform
    text = f"Digest {uuid.uuid4().hex[:8]}: nothing is stuck."
    p.director.script = answer(text)
    schedule = Schedule(
        name=f"e2e-{uuid.uuid4().hex[:8]}",  # a slot of its own on every run of the test
        team=TEAM,
        agent=AGENT,
        cron="0 9 * * *",
        channel=p.channel,
        prompt="Post the digest.",
    )
    now = datetime.now(UTC).replace(hour=9, minute=0, second=30, microsecond=0)
    since = int((datetime.now(UTC) - timedelta(seconds=5)).timestamp() * 1000)

    def worker() -> Scheduler:
        return Scheduler(p.pool, [schedule], p.chat, p.config_dir, p.catalog, timedelta(hours=1))

    assert await worker().tick(now) == {schedule.name: "started"}
    assert await worker().tick(now) == {schedule.name: "duplicate"}  # another worker

    async def posts() -> list[dict]:
        return [
            post
            for post in await p.member.channel_posts(p.channel_id, since)
            if post["user_id"] == p.bot_id and post["message"] == text
        ]

    [post] = await wait_for(posts, "the digest in the channel")
    assert not post.get("root_id")  # a new post, not a reply in a thread
    assert "Post the digest." in p.director.prompts[-1]

    # A crash after the post, before the job's end: the job is taken up again.
    key = f"schedule:{schedule.name}:%"

    async def done() -> bool:
        async with p.pool.connection() as conn:
            cur = await conn.execute(
                "SELECT j.status = 'done' FROM jobs j JOIN events e ON e.id = j.event_id"
                " WHERE e.dedup_key LIKE %s",
                (key,),
            )
            row = await cur.fetchone()
        return bool(row and row[0])

    await wait_for(done, "the job's end")
    async with p.pool.connection() as conn:
        await conn.execute(
            "UPDATE jobs SET status = 'queued', available_at = now(), lease_owner = NULL"
            " WHERE event_id = (SELECT id FROM events WHERE dedup_key LIKE %s)",
            (key,),
        )
    await wait_for(done, "the job taken up again")
    await asyncio.sleep(2)  # any second post would be in by now
    assert len(await posts()) == 1
