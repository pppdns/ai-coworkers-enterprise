"""Contract tests against the seeded Redmine (M36 layer check): what the server does is what
Redmine does, as the requester, with Redmine's own permissions (S4, D4).

Writes go only to the private project ``platform-tests``, where ``tobias.brandt`` (Ingest) is a
Developer; ``julia.becker`` (Sales) is in neither it nor the private ``people`` project. Both are
the development seed's people (``dev/seed/people.yaml``).
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import httpx
import pytest
from coworkers_mcp_redmine import build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

pytestmark = pytest.mark.redmine

PROJECT = "platform-tests"
MEMBER, MEMBER_NAME = "tobias.brandt", "Tobias Brandt"
OUTSIDER = "julia.becker"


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
        MEMBER,
    )
    issue_id = created["id"]
    assert (created["subject"], created["tracker"]) == (subject, "Support")

    await _call("add_comment", {"issue_id": issue_id, "text": f"Note {token}"}, MEMBER)
    got = await _call("get_issue", {"issue_id": issue_id}, MEMBER)
    assert (created["audience"], got["audience"]) == ("restricted", "restricted")  # private project
    assert got["description"].endswith("(via the agent contract-test)")
    assert [c["text"] for c in got["comments"]] == [
        f"Note {token}\n\n(via the agent contract-test)"
    ]
    assert got["comments"][0]["by"] == MEMBER_NAME  # written as them, not the admin (S4)

    found = await _call("search_issues", {"query": token, "project": PROJECT}, MEMBER)
    assert [f["id"] for f in found] == [issue_id]

    changed = await _call(
        "update_issue",
        {"issue_id": issue_id, "subject": subject + " (edited)", "assignee": MEMBER},
        MEMBER,
    )
    assert (changed["subject"], changed["assigned_to"]) == (subject + " (edited)", MEMBER_NAME)

    closed = await _call("close_issue", {"issue_id": issue_id, "comment": "Done."}, MEMBER)
    assert closed["status"] == "Closed"
    still_open = await _call("search_issues", {"query": token, "project": PROJECT}, MEMBER)
    assert still_open == []
    every = await _call(
        "search_issues", {"query": token, "project": PROJECT, "open_only": False}, MEMBER
    )
    assert [f["id"] for f in every] == [issue_id]


async def test_a_ticket_in_a_public_project_is_marked_public() -> None:
    found = await _call("search_issues", {"query": "a", "project": "it", "limit": 3}, OUTSIDER)
    assert found, "the public project it has tickets in the seed"
    assert {f["audience"] for f in found} == {"public"}


async def test_someone_outside_the_project_sees_and_writes_nothing() -> None:
    created = await _call(
        "create_issue",
        {"project": PROJECT, "subject": f"Private {uuid.uuid4().hex[:8]}", "description": "x"},
        MEMBER,
    )
    with pytest.raises(ToolError, match="wasn't found, or the requester can't see it"):
        await _call("get_issue", {"issue_id": created["id"]}, OUTSIDER)
    assert await _call("search_issues", {"query": created["subject"]}, OUTSIDER) == []
    with pytest.raises(ToolError, match="wasn't found, or the requester can't see it"):
        await _call("update_issue", {"issue_id": created["id"], "subject": "x"}, OUTSIDER)
    with pytest.raises(ToolError):
        await _call(
            "create_issue", {"project": "people", "subject": "x", "description": "x"}, OUTSIDER
        )
    with pytest.raises(ToolError):
        await _call("close_issue", {"issue_id": created["id"]}, OUTSIDER)
    await _call("close_issue", {"issue_id": created["id"]}, MEMBER)


async def test_a_link_needs_both_tickets_in_sight_and_the_right_to_link() -> None:
    async def made(subject: str) -> int:
        args = {"project": PROJECT, "subject": subject, "description": "x"}
        return (await _call("create_issue", args, MEMBER))["id"]

    token = uuid.uuid4().hex[:8]
    report, bug = await made(f"Report {token}"), await made(f"Bug {token}")
    linked = await _call("link_issues", {"issue_id": report, "other_id": bug}, MEMBER)
    assert (linked["id"], linked["other_id"]) == (report, bug)
    got = await _call("get_issue", {"issue_id": bug}, MEMBER)
    assert [(r["relation"], r["id"]) for r in got["related"]] == [("relates", report)]

    with pytest.raises(ToolError, match="wasn't found, or the requester can't see it"):
        await _call("link_issues", {"issue_id": report, "other_id": bug}, OUTSIDER)
    # A ticket in the private people project, which the member can't see, can't be linked to.
    async with httpx.AsyncClient(
        base_url=os.environ["COWORKERS_TEST_REDMINE_URL"],
        headers={"X-Redmine-API-Key": os.environ["COWORKERS_TEST_REDMINE_API_KEY"]},
    ) as admin:
        found = await admin.get("/issues.json", params={"project_id": "people", "limit": 1})
        [hidden] = [i["id"] for i in found.raise_for_status().json()["issues"]]
    with pytest.raises(ToolError):
        await _call("link_issues", {"issue_id": report, "other_id": hidden}, MEMBER)
    got = await _call("get_issue", {"issue_id": report}, MEMBER)
    assert [r["id"] for r in got["related"]] == [bug]
    for issue in (report, bug):
        await _call("close_issue", {"issue_id": issue}, MEMBER)


@pytest.mark.parametrize(
    ("login", "message"),
    [("no.such.person", "no active Redmine account")],  # no requester at all: the unit tests
)
async def test_a_call_for_nobody_or_an_unknown_person_is_refused(
    login: str | None, message: str
) -> None:
    with pytest.raises(ToolError, match=message):
        await _call("search_issues", {"query": "vpn"}, login)
