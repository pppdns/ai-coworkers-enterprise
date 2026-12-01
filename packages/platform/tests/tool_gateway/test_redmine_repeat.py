"""The repeat check proven against the seeded Redmine (M15, MS2): a write repeated in the same
run, whether the model asks twice or a step runs again after a failure, files one ticket."""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from coworkers_mcp_redmine import build_server
from fakes.runtime import CATALOG, SEED_MEMBER, Harness, message, write_spec
from psycopg_pool import AsyncConnectionPool
from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ToolCallPart

from coworkers_platform.audit import for_run
from coworkers_platform.runs import load_run, submit
from coworkers_platform.tool_gateway import ToolGateway

pytestmark = [pytest.mark.db, pytest.mark.redmine]


@dataclass
class FailOnceAfterWrite(AbstractCapability[Any]):
    """The worker dies (here: raises) after the ticket was filed and logged, before the step was
    saved, so the job is retried and the step runs again (M14)."""

    failed: bool = False

    async def wrap_tool_execute(
        self, ctx: RunContext[Any], *, call: ToolCallPart, tool_def: Any, args: Any, handler: Any
    ) -> Any:
        result = await handler(args)
        if call.tool_name == "redmine_create_issue" and not self.failed:
            self.failed = True
            raise RuntimeError("worker died after the write")
        return result


def _redmine(method: str, path: str, **kwargs: Any) -> httpx.Response:
    resp = httpx.request(
        method,
        os.environ["COWORKERS_TEST_REDMINE_URL"] + path,
        headers={"X-Redmine-API-Key": os.environ["COWORKERS_TEST_REDMINE_API_KEY"]},
        **kwargs,
    )
    resp.raise_for_status()
    return resp


def _tickets_with(subject: str) -> list[int]:
    params = {"project_id": "platform-tests", "status_id": "*", "subject": f"~{subject}"}
    return [i["id"] for i in _redmine("GET", "/issues.json", params=params).json()["issues"]]


async def test_a_repeated_write_files_one_ticket(db_url: str, tmp_path: Path) -> None:
    subject = f"Repeat proof {uuid.uuid4().hex[:12]}"
    create = (
        "redmine_create_issue",
        {"project": "platform-tests", "subject": subject, "description": "From a test."},
    )
    write_spec(tmp_path)
    server = build_server(
        os.environ["COWORKERS_TEST_REDMINE_URL"], os.environ["COWORKERS_TEST_REDMINE_API_KEY"]
    )
    async with AsyncConnectionPool(db_url, open=False) as pool:
        await submit(pool, message(by=SEED_MEMBER), config_dir=tmp_path, catalog=CATALOG)
        h = Harness(
            pool,
            tmp_path,
            "file",
            gate=FailOnceAfterWrite(),
            script=[create, create],  # the model asks twice, too
            tools=ToolGateway({"redmine": server}),
        )
        assert await h.drain(skip_backoff=True) == 2  # failed once, then finished
        async with pool.connection() as conn:
            cur = await conn.execute("SELECT id FROM runs")
            [(run_id,)] = await cur.fetchall()
            run = await load_run(conn, run_id)
            kinds = [e.kind for e in await for_run(conn, run_id)]
    assert run is not None and run.status == "done"
    assert kinds.count("tool_call") == 1
    assert kinds.count("tool_call_repeated") == 2  # the rerun step, and the model's second ask
    tickets = _tickets_with(subject)
    for ticket in tickets:  # leave only closed tickets behind
        _redmine("PUT", f"/issues/{ticket}.json", json={"issue": {"status_id": 5}})
    assert len(tickets) == 1
