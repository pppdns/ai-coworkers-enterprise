"""Reads of run data filtered by the reader (M13): the requester and platform admins see a run,
nobody else does, and every admin view is audit-logged. Admins see a run with no requester."""

import uuid

import pytest
from fakes.rows import insert_run
from psycopg_pool import AsyncConnectionPool

from coworkers_platform.audit import for_run
from coworkers_platform.rundata import audit_view

pytestmark = pytest.mark.db
ADMINS = ["admin"]


@pytest.mark.parametrize(
    ("requester", "reader", "sees", "logged"),
    [
        ("carol.wu", "carol.wu", True, False),  # the requester
        ("carol.wu", "dan.ng", False, False),  # a teammate or channel member: no (D4)
        ("carol.wu", "admin", True, True),  # a platform admin, logged
        (None, "admin", True, True),  # a scheduled run: admins only
        (None, "carol.wu", False, False),
    ],
)
async def test_who_sees_a_run(
    db_url: str, requester: str | None, reader: str, sees: bool, logged: bool
) -> None:
    async with AsyncConnectionPool(db_url, open=False) as pool, pool.connection() as conn:
        run_id = await insert_run(conn, requester=requester)
        view = await audit_view(conn, run_id, reader, ADMINS, via="console")
        entries = await for_run(conn, run_id)
    assert (view is not None) is sees
    viewed = [(e.body["reader"], e.body["via"]) for e in entries if e.kind == "run_viewed"]
    assert viewed == ([(reader, "console")] if logged else [])


async def test_an_unknown_run_looks_like_someone_elses(db_url: str) -> None:
    async with AsyncConnectionPool(db_url, open=False) as pool, pool.connection() as conn:
        assert await audit_view(conn, uuid.uuid7(), "admin", ADMINS) is None
