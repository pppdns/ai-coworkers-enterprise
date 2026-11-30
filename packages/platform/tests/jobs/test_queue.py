"""The queue: oldest first, a claimed job is skipped by other workers, an expired lease is
claimed again with its attempts counted, and a lost lease can't settle the job (M14, M18)."""

import asyncio

import psycopg
import pytest
from fakes.rows import TEAM, insert_run

from coworkers_platform.jobs import claim, enqueue, finish, renew, retry_later

pytestmark = pytest.mark.db


async def _connect(db_url: str) -> psycopg.AsyncConnection:
    return await psycopg.AsyncConnection.connect(db_url, autocommit=True)


async def _enqueue(conn: psycopg.AsyncConnection) -> int:
    run_id = await insert_run(conn)
    return await enqueue(conn, run_id=run_id, team=TEAM, requester="carol.wu", kind="start")


async def test_jobs_are_claimed_oldest_first_and_never_twice(db_url: str) -> None:
    async with await _connect(db_url) as a, await _connect(db_url) as b:
        first, second = await _enqueue(a), await _enqueue(a)
        async with a.transaction():  # a's claim holds its row lock until commit
            job_a = await claim(a, "worker-a", 30)
            job_b = await claim(b, "worker-b", 30)
            assert job_b is not None
            assert (job_a and job_a.id, job_b.id) == (first, second)
            assert await claim(b, "worker-b", 30) is None


async def test_an_expired_lease_is_claimed_again(db_url: str) -> None:
    async with await _connect(db_url) as conn:
        job_id = await _enqueue(conn)
        job = await claim(conn, "crashed", 0.2)
        assert job is not None
        assert job.attempts == 1
        assert await claim(conn, "other", 30) is None  # lease still held
        await asyncio.sleep(0.3)
        again = await claim(conn, "other", 30)
        assert again is not None
        assert (again.id, again.attempts) == (job_id, 2)
        # The crashed worker lost the job: it can neither renew nor settle it.
        assert not await renew(conn, job_id, "crashed", 30)
        assert not await finish(conn, job_id, "crashed")
        assert await finish(conn, job_id, "other")


async def test_a_job_retried_later_waits_for_its_delay(db_url: str) -> None:
    async with await _connect(db_url) as conn:
        job_id = await _enqueue(conn)
        assert await claim(conn, "w", 30)
        assert await retry_later(conn, job_id, "w", 0.2, "boom")
        assert await claim(conn, "w", 30) is None
        await asyncio.sleep(0.3)
        job = await claim(conn, "w", 30)
        assert job is not None
        assert job.attempts == 2
