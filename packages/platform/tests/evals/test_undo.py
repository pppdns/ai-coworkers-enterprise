"""Undoing a case's writes (M27): a comment the case made is deleted once, and only that one,
though a run is undone twice; anyone else's comment with the same text stays, older or newer."""

from __future__ import annotations

import contextlib
import json
import logging
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest

from coworkers_platform.evals import runner
from coworkers_platform.identity import SameLogin

LOGGED = datetime(2026, 11, 29, 12, 0, 30, tzinfo=UTC)  # when the case's call was logged


class _Pool:
    @contextlib.asynccontextmanager
    async def connection(self) -> AsyncGenerator[None]:
        yield None


def _entry(id_: int, tool: str, args: dict[str, Any], **body_: Any) -> SimpleNamespace:
    body = {"args": args, "risk": "write", "outcome": "ok", "result": {"commented": True}}
    body |= body_
    return SimpleNamespace(
        id=id_, kind="tool_call", tool=tool, body=body, agent="help-bot",
        requester="alice", created_at=LOGGED,
    )  # fmt: skip


async def test_only_the_cases_own_comment_is_undone_and_only_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    signed = "Out of date.\n\n(via the agent help-bot)"
    journals = [
        {"id": 1, "notes": "Out of date.", "created_on": "2026-11-29T11:00:00Z"},  # a person's
        {"id": 2, "notes": signed, "created_on": "2026-11-29T12:00:29Z"},  # the case's
        {"id": 3, "notes": "Out of date.", "created_on": "2026-11-29T12:00:40Z"},  # newer
    ]
    deleted: list[int] = []

    def redmine(request: httpx.Request) -> httpx.Response:
        if request.method == "PUT":
            assert json.loads(request.content) == {"journal": {"notes": ""}}
            jid = int(request.url.path.split("/")[-1].removesuffix(".json"))
            journals[:] = [j for j in journals if j["id"] != jid]
            deleted.append(jid)
            return httpx.Response(204)
        return httpx.Response(200, json={"issue": {"journals": journals}})

    def gitea(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET", "nothing of the case's on the issue to delete"
        # The case's text, but another author's: not the case's.
        theirs = {"id": 9, "user": {"login": "someone.else"}, "body": "Ping.\n\n(via the "
                  "agent help-bot)", "created_at": "2026-11-29T12:00:29Z"}  # fmt: skip
        return httpx.Response(200, json=[theirs])

    entries = [
        _entry(10, "redmine.add_comment", {"issue_id": 342, "text": "Out of date."}),
        _entry(11, "gitea.comment", {"repo": "org/auth", "number": 3, "text": "Ping."}),
        # A call still waiting when the run stopped wrote nothing: nothing to take back.
        _entry(12, "gitea.request_review", {"repo": "org/auth", "number": 3}, outcome="waiting"),
    ]

    async def for_run(_conn: Any, _run_id: uuid.UUID) -> list[Any]:
        return entries

    monkeypatch.setattr(runner, "for_run", for_run)
    clients = {
        name: httpx.AsyncClient(base_url="http://x", transport=httpx.MockTransport(handle))
        for name, handle in (("redmine", redmine), ("gitea", gitea))
    }
    env = runner.EvalEnv(
        **cast(
            Any,
            dict.fromkeys(
                ("settings", "enabled", "catalog", "chat", "models", "tools", "config_dir")
            ),
        ),
        pool=cast(Any, _Pool()),
        data=cast(Any, None),
        admin=clients,
        accounts=SameLogin(),
    )
    run_id = uuid.uuid4()
    with caplog.at_level(logging.WARNING):
        await env._undo(run_id)
        await env._undo(run_id)  # the pass at close
    assert deleted == [2]
    assert [j["id"] for j in journals] == [1, 3]
    assert [getattr(r, "tool", None) for r in caplog.records] == ["gitea.comment"]  # once


async def test_a_scheduled_runs_comment_is_undone_though_no_one_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A run with no requester comments as its bot (D40): its text, footer and time find it."""
    comments = [
        {"id": 8, "user": {"login": "standup-x"}, "body": "Ping.", "created_at": "2026-11-29T12:00:29Z"},
        {"id": 9, "user": {"login": "standup-x"}, "body": "Ping.\n\n(via the agent help-bot)",
         "created_at": "2026-11-29T12:00:29Z"},
    ]  # fmt: skip
    deleted: list[str] = []

    def gitea(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            deleted.append(request.url.path.rsplit("/", 1)[-1])
            return httpx.Response(204)
        return httpx.Response(200, json=comments)

    # The docs servers credit the agent alone, with no one to name (R15c).
    wiki = {"id": 4, "created_at": "2026-11-29T12:00:29Z"}
    html = {4: "<p>Stale.</p><p><em>(via help-bot)</em></p>"}

    def bookstack(request: httpx.Request) -> httpx.Response:
        if request.method == "DELETE":
            deleted.append(f"wiki {request.url.path.rsplit('/', 1)[-1]}")
            return httpx.Response(204)
        if request.url.path == "/api/comments":
            return httpx.Response(200, json={"data": [wiki]})
        return httpx.Response(200, json={"html": html[4]})

    entries = [
        _entry(11, "gitea.comment", {"repo": "org/auth", "number": 3, "text": "Ping."}),
        _entry(12, "bookstack.comment_on_page", {"page_id": 7, "text": "Stale."}),
    ]
    for entry in entries:
        entry.requester = None

    async def for_run(_conn: Any, _run_id: uuid.UUID) -> list[Any]:
        return entries

    monkeypatch.setattr(runner, "for_run", for_run)
    env = runner.EvalEnv(
        **cast(
            Any,
            dict.fromkeys(
                ("settings", "enabled", "catalog", "chat", "models", "tools", "config_dir")
            ),
        ),
        pool=cast(Any, _Pool()),
        data=cast(Any, None),
        admin={
            name: httpx.AsyncClient(base_url="http://x", transport=httpx.MockTransport(handle))
            for name, handle in (("gitea", gitea), ("bookstack", bookstack))
        },
        accounts=SameLogin(),
    )
    await env._undo(uuid.uuid4())
    assert deleted == ["9", "wiki 4"]
