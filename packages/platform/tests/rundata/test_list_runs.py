"""Listing runs by reader (M13, R16): a platform admin sees every run, scheduled ones included;
anyone else sees only their own, whatever filter they pass (D4)."""

import pytest
from fakes.rows import insert_run
from psycopg_pool import AsyncConnectionPool

from coworkers_platform.rundata import list_runs

pytestmark = pytest.mark.db
ADMINS = ["admin"]


async def test_a_reader_sees_their_own_runs_and_an_admin_sees_all(db_url: str) -> None:
    async with AsyncConnectionPool(db_url, open=False) as pool, pool.connection() as conn:
        carol = await insert_run(conn, "carol.wu")
        dan = await insert_run(conn, "dan.ng", agent="helper", team="sales", status="waiting")
        scheduled = await insert_run(conn, None, status="done")
        mine = [r.id for r in await list_runs(conn, "carol.wu", ADMINS)]
        # A filter naming someone else's runs doesn't widen what a non-admin sees.
        snooping = await list_runs(conn, "carol.wu", ADMINS, requester="dan.ng")
        every = [r.id for r in await list_runs(conn, "admin", ADMINS)]
        waiting = [r.id for r in await list_runs(conn, "admin", ADMINS, status="waiting")]
        sales = [r.id for r in await list_runs(conn, "admin", ADMINS, team="sales")]
        first = await list_runs(conn, "admin", ADMINS, limit=2)
        rest = [r.id for r in await list_runs(conn, "admin", ADMINS, before=first[-1].id)]
    assert mine == [carol]
    assert snooping == []
    assert every == [scheduled, dan, carol]  # newest first
    assert waiting == [dan]
    assert sales == [dan]
    assert [r.id for r in first] == [scheduled, dan]
    assert rest == [carol]
