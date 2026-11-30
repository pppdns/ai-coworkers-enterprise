"""Contract tests against the seeded Redmine (M36 layer check): what the server does is what
Redmine does, as the requester, with Redmine's own permissions (S4, D4).

Writes go only to the private project ``platform-tests``, where ``lena.rossi`` is a Developer;
``ada.tanaka`` (Sales) is in neither it nor ``eng``.
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import pytest
from coworkers_mcp_redmine import build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

pytestmark = pytest.mark.redmine

PROJECT = "platform-tests"


def _as(login: str | None) -> dict[str, Any] | None:
    return {"act_as": login, "agent": "contract-test", "run_id": "t"} if login else None


async def _call(tool: str, args: dict[str, Any], login: str | None) -> Any:
    server = build_server(
        os.environ["COWORKERS_TEST_REDMINE_URL"], os.environ["COWORKERS_TEST_REDMINE_API_KEY"]
    )
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=_as(login))
    content = result.structured_content or {}
    return content.get("result", content)


async def test_a_ticket_lifecycle_as_a_member() -> None:
    token = uuid.uuid4().hex[:12]
    subject = f"Contract test {token}"
    created = await _call(
        "create_issue",
        {
            "project": PROJECT,
            "subject": subject,
            "description": "Filed by a test.",
            "tracker": "Support",
        },
        "lena.rossi",
    )
    issue_id = created["id"]
    assert (created["subject"], created["tracker"]) == (subject, "Support")

    await _call("add_comment", {"issue_id": issue_id, "text": f"Note {token}"}, "lena.rossi")
    got = await _call("get_issue", {"issue_id": issue_id}, "lena.rossi")
    assert (created["audience"], got["audience"]) == ("restricted", "restricted")  # private project
    assert got["description"].endswith("(via the Foo agent contract-test)")
    assert [c["text"] for c in got["comments"]] == [
        f"Note {token}\n\n(via the Foo agent contract-test)"
    ]
    assert got["comments"][0]["by"] == "Lena Rossi"  # written as her, not the admin (S4)

    found = await _call("search_issues", {"query": token, "project": PROJECT}, "lena.rossi")
    assert [f["id"] for f in found] == [issue_id]

    changed = await _call(
        "update_issue",
        {"issue_id": issue_id, "subject": subject + " (edited)", "assignee": "lena.rossi"},
        "lena.rossi",
    )
    assert (changed["subject"], changed["assigned_to"]) == (subject + " (edited)", "Lena Rossi")

    closed = await _call("close_issue", {"issue_id": issue_id, "comment": "Done."}, "lena.rossi")
    assert closed["status"] == "Closed"
    still_open = await _call("search_issues", {"query": token, "project": PROJECT}, "lena.rossi")
    assert still_open == []
    every = await _call(
        "search_issues", {"query": token, "project": PROJECT, "open_only": False}, "lena.rossi"
    )
    assert [f["id"] for f in every] == [issue_id]


async def test_a_ticket_in_a_public_project_is_marked_public() -> None:
    found = await _call("search_issues", {"query": "a", "project": "it", "limit": 3}, "ada.tanaka")
    assert found, "the public project it has tickets in the seed"
    assert {f["audience"] for f in found} == {"public"}


async def test_someone_outside_the_project_sees_and_writes_nothing() -> None:
    created = await _call(
        "create_issue",
        {"project": PROJECT, "subject": f"Private {uuid.uuid4().hex[:8]}", "description": "x"},
        "lena.rossi",
    )
    with pytest.raises(ToolError, match="wasn't found, or the requester can't see it"):
        await _call("get_issue", {"issue_id": created["id"]}, "ada.tanaka")
    assert await _call("search_issues", {"query": created["subject"]}, "ada.tanaka") == []
    with pytest.raises(ToolError, match="wasn't found, or the requester can't see it"):
        await _call("update_issue", {"issue_id": created["id"], "subject": "x"}, "ada.tanaka")
    with pytest.raises(ToolError):
        await _call(
            "create_issue", {"project": "eng", "subject": "x", "description": "x"}, "ada.tanaka"
        )
    with pytest.raises(ToolError):
        await _call("close_issue", {"issue_id": created["id"]}, "ada.tanaka")
    await _call("close_issue", {"issue_id": created["id"]}, "lena.rossi")


@pytest.mark.parametrize(
    ("login", "message"),
    [("no.such.person", "no active Redmine account")],  # no requester at all: the unit tests
)
async def test_a_call_for_nobody_or_an_unknown_person_is_refused(
    login: str | None, message: str
) -> None:
    with pytest.raises(ToolError, match=message):
        await _call("search_issues", {"query": "vpn"}, login)
