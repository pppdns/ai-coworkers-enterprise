"""The worker role. MS0 has no jobs yet: it checks the database, then idles with a heartbeat
file that the container's healthcheck reads. MS1 moves job handling into ``runs``."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal

from foo_platform.db import create_pool, ping
from foo_platform.settings import Settings

log = logging.getLogger(__name__)


async def run_worker(settings: Settings) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    pool = create_pool(settings.database_url.get_secret_value(), max_size=2)
    await pool.open(wait=False)
    try:
        log.info("worker started")
        while not stop.is_set():
            if await ping(pool):
                settings.worker_heartbeat_file.touch()
            else:
                log.warning("database unreachable")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=settings.worker_heartbeat_seconds)
    finally:
        await pool.close()
        log.info("worker stopped")
