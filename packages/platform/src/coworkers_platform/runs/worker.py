"""The worker role (S1): claims jobs, at most ``worker_concurrency`` at once (M18), each under
a lease it renews; an expired lease is how a crashed worker is noticed (M14). It wakes on
``NOTIFY coworkers_jobs`` and also looks every ``job_poll_seconds``."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import socket
import uuid
from pathlib import Path

import psycopg
from psycopg import sql

from coworkers_platform import jobs
from coworkers_platform.jobs import Job
from coworkers_platform.runs.execute import Runtime, execute, give_up_or_retry

log = logging.getLogger(__name__)


def worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"


async def _listen(database_url: str, wake: asyncio.Event, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as conn:
                await conn.execute(sql.SQL("LISTEN {}").format(sql.Identifier(jobs.CHANNEL)))
                while not stop.is_set():
                    async for _ in conn.notifies(timeout=1.0):
                        wake.set()
        except psycopg.Error:
            log.warning("job listener lost its connection; retrying")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=2.0)


async def _handle(rt: Runtime, job: Job, owner: str, lease: float) -> None:
    task = asyncio.current_task()
    assert task is not None

    async def renew() -> None:
        while True:
            await asyncio.sleep(lease / 3)
            async with rt.pool.connection() as conn:
                if not await jobs.renew(conn, job.id, owner, lease):
                    log.warning("lost the lease; stopping the job", extra={"job_id": job.id})
                    task.cancel()
                    return

    renewer = asyncio.create_task(renew())
    try:
        await execute(rt, job, owner)
    except asyncio.CancelledError:
        raise  # shutdown or a lost lease: the lease expires and the job is claimed again
    except Exception as e:
        log.exception("job failed", extra={"job_id": job.id, "run_id": str(job.run_id)})
        await give_up_or_retry(rt, job, owner, e)
    finally:
        renewer.cancel()


async def run_worker(
    rt: Runtime,
    *,
    database_url: str,
    concurrency: int,
    lease_seconds: float,
    poll_seconds: float,
    stop: asyncio.Event,
    heartbeat_file: Path | None = None,
    owner: str | None = None,
) -> None:
    owner = owner or worker_id()
    wake = asyncio.Event()
    listener = asyncio.create_task(_listen(database_url, wake, stop))
    running: set[asyncio.Task[None]] = set()
    log.info("worker listening for jobs", extra={"owner": owner, "concurrency": concurrency})
    try:
        while not stop.is_set():
            if heartbeat_file is not None:
                await asyncio.to_thread(heartbeat_file.touch)
            wake.clear()
            while len(running) < concurrency:
                try:
                    async with rt.pool.connection() as conn:
                        job = await jobs.claim(conn, owner, lease_seconds)
                except psycopg.Error:
                    # A database blip: keep the heartbeat and the running jobs, look again.
                    log.warning("couldn't claim a job; database unreachable?", exc_info=True)
                    break
                if job is None:
                    break
                task = asyncio.create_task(_handle(rt, job, owner, lease_seconds))
                running.add(task)
                task.add_done_callback(lambda t: (running.discard(t), wake.set()))
            waiters = [asyncio.create_task(wake.wait()), asyncio.create_task(stop.wait())]
            await asyncio.wait(waiters, timeout=poll_seconds, return_when=asyncio.FIRST_COMPLETED)
            for w in waiters:
                w.cancel()
    finally:
        listener.cancel()
        for task in list(running):
            task.cancel()
        await asyncio.gather(listener, *running, return_exceptions=True)
        log.info("worker stopped", extra={"owner": owner})
