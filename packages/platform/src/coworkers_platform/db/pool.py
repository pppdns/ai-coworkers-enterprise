"""The connection pool for the platform's database (M30)."""

from __future__ import annotations

import psycopg
from psycopg_pool import AsyncConnectionPool


def create_pool(database_url: str, *, max_size: int = 10) -> AsyncConnectionPool:
    """A pool that isn't open yet: ``await pool.open()`` at startup, ``close()`` at shutdown."""
    return AsyncConnectionPool(database_url, min_size=1, max_size=max_size, open=False)


async def ping(pool: AsyncConnectionPool) -> bool:
    try:
        async with pool.connection(timeout=2) as conn:
            await conn.execute("SELECT 1")
    except psycopg.Error:  # PoolTimeout is one too
        return False
    return True
