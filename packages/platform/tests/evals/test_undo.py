"""Undoing a case's writes (M27): a comment the case made is deleted once, and only that one,
though a run is undone twice; a person's comment with the same text stays (D19)."""

from __future__ import annotations

import contextlib
import json
import logging
import uuid
from collections.abc import AsyncGenerator
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest

from foo_platform.evals import runner


class _Pool:
    @contextlib.asynccontextmanager
    async def connection(self) -> AsyncGenerator[None]:
        yield None


async def test_a_comment_is_undone_once_and_a_persons_stays(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    journals = [
        {"id": 1, "notes": "Out of date."},  # a person's, older
        {"id": 2, "notes": "Out of date.\n\n(via the Foo agent helpdesk)"},  # the case's
    ]
    deleted: list[str] = []

    def redmine(request: httpx.Request) -> httpx.Response:
        if request.method == "PUT":
            assert json.loads(request.content) == {"journal": {"notes": ""}}
            jid = int(request.url.path.split("/")[-1].removesuffix(".json"))
            journals[:] = [j for j in journals if j["id"] != jid]
            deleted.append(f"journal {jid}")
            return httpx.Response(204)
        return httpx.Response(200, json={"issue": {"journals": journals}})

    def gitea(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET", "nothing of the case's on the issue to delete"
        return httpx.Response(200, json=[{"id": 9, "body": "Someone else's."}])

    entries = [
        SimpleNamespace(
            id=10,
            kind="tool_call",
            tool="redmine.add_comment",
            body={"args": {"issue_id": 342, "text": "Out of date."}, "result": {"commented": True}},
        ),
        SimpleNamespace(
            id=11,
            kind="tool_call",
            tool="gitea.comment",
            body={"args": {"repo": "foo/auth", "number": 3, "text": "Ping."}, "result": {}},
        ),
    ]

    async def for_run(_conn: Any, _run_id: uuid.UUID) -> list[Any]:
        return entries

    monkeypatch.setattr(runner, "for_run", for_run)
    clients = {
        name: httpx.AsyncClient(base_url="http://x", transport=httpx.MockTransport(handle))
        for name, handle in (("redmine", redmine), ("gitea", gitea))
    }
    env = runner.EvalEnv(
        **cast(Any, dict.fromkeys(("settings", "chat", "models", "tools", "config_dir"))),
        pool=cast(Any, _Pool()),
        refs={},
        admin=clients,
    )
    run_id = uuid.uuid4()
    with caplog.at_level(logging.WARNING):
        await env._undo(run_id)
        await env._undo(run_id)  # the pass at close
    assert deleted == ["journal 2"]
    assert [j["id"] for j in journals] == [1]
    assert [getattr(r, "tool", None) for r in caplog.records] == ["gitea.comment"]  # once
