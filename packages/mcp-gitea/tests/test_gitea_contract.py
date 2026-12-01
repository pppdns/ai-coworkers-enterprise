"""Contract tests against the seeded Gitea (M36 layer check): what the server does is what Gitea
does, as the requester, with Gitea's own permissions (S4, D4, D28).

Writes go only to the private repo ``meterwise/platform-tests``, where ``tobias.brandt`` and
``felix.amoah`` (Ingest) are writers and ``victor.lindgren`` (Sales) only reads.
``julia.becker`` (Sales) has no Gitea account. All are the development seed's people
(``dev/seed/people.yaml``); ``scripts/test-layer`` sets up the repo.
"""

from __future__ import annotations

import base64
import os
import uuid
from typing import Any

import httpx
import pytest
from coworkers_mcp_gitea import build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

pytestmark = pytest.mark.gitea

ORG = "meterwise"
REPO = f"{ORG}/platform-tests"
WRITER, AUTHOR, READER = "tobias.brandt", "felix.amoah", "victor.lindgren"
NO_ACCOUNT = "julia.becker"


def _as(login: str) -> dict[str, Any]:
    return {"act_as": login, "agent": "contract-test", "run_id": "t"}


async def _call(tool: str, args: dict[str, Any], login: str) -> Any:
    server = build_server(
        os.environ["COWORKERS_TEST_GITEA_URL"], os.environ["COWORKERS_TEST_GITEA_TOKEN"]
    )
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=_as(login))
    content = result.structured_content or {}
    return content.get("result", content)


def _open_pr_as(author: str) -> int:
    """A throwaway branch with one file and its pull request, made directly as ``author``."""
    token = uuid.uuid4().hex[:10]
    headers = {
        "Authorization": f"token {os.environ['COWORKERS_TEST_GITEA_TOKEN']}",
        "Sudo": author,
    }
    api = os.environ["COWORKERS_TEST_GITEA_URL"] + "/api/v1/repos/" + REPO
    with httpx.Client(headers=headers, timeout=20) as http:
        http.post(
            f"{api}/contents/notes/{token}.md",
            json={
                "content": base64.b64encode(f"note {token}\n".encode()).decode(),
                "message": f"Add note {token}",
                "branch": "main",
                "new_branch": f"test-{token}",
            },
        ).raise_for_status()
        pr = http.post(
            f"{api}/pulls",
            json={"title": f"Contract test {token}", "head": f"test-{token}", "base": "main"},
        )
        pr.raise_for_status()
        return pr.json()["number"]


async def test_a_pull_request_reviewed_approved_and_merged_as_the_requester() -> None:
    number = _open_pr_as(AUTHOR)
    asked = await _call(
        "request_review",
        {"repo": REPO, "number": number, "reviewers": [WRITER]},
        AUTHOR,
    )
    assert asked["requested_reviewers"] == [WRITER]
    assert asked["audience"] == "restricted"  # a private repo

    # Gitea, not the server, refuses an author's approval of their own pull request.
    with pytest.raises(ToolError, match="refused"):
        await _call("approve_pr", {"repo": REPO, "number": number}, AUTHOR)

    approved = await _call("approve_pr", {"repo": REPO, "number": number}, WRITER)
    assert approved["approved_by"] == WRITER
    await _call("comment", {"repo": REPO, "number": number, "text": "Looks fine."}, WRITER)
    merged = await _call("merge_pr", {"repo": REPO, "number": number}, WRITER)
    assert merged["state"] == "merged"

    got = await _call("get_pull_request", {"repo": REPO, "number": number}, WRITER)
    assert any(r["by"] == WRITER and r["state"] == "APPROVED" for r in got["reviews"])
    assert got["age_days"] == 0


async def test_an_issue_opened_and_closed_as_the_requester() -> None:
    token = uuid.uuid4().hex[:10]
    created = await _call(
        "create_issue",
        {"repo": REPO, "title": f"Contract {token}", "body": "From a test."},
        WRITER,
    )
    closed = await _call(
        "close_issue", {"repo": REPO, "number": created["number"], "comment": "Done."}, WRITER
    )
    assert closed["state"] == "closed"


async def test_reads_as_an_engineer() -> None:
    owners = await _call(
        "get_file", {"repo": f"{ORG}/event-pipeline", "path": "CODEOWNERS"}, WRITER
    )
    assert f"@{ORG}/eng-ingest" in owners["text"]
    # Gitea shows a team's members only to the team (and the org's owners).
    team = await _call("team_members", {"org": ORG, "team": "eng-ingest"}, WRITER)
    assert WRITER in [m["login"] for m in team["members"]]
    with pytest.raises(ToolError, match="can't see it"):
        await _call("team_members", {"org": ORG, "team": "eng-ingest"}, READER)
    found = await _call("search_repos", {"query": "event-pipeline"}, WRITER)
    assert f"{ORG}/event-pipeline" in [r["repo"] for r in found]


async def test_a_reader_cant_merge_and_a_stranger_cant_read() -> None:
    number = _open_pr_as(AUTHOR)
    with pytest.raises(ToolError, match="refused"):  # they see it, so it's Gitea that refuses
        await _call("merge_pr", {"repo": REPO, "number": number}, READER)
    with pytest.raises(ToolError, match="no Gitea account"):
        await _call("get_pull_request", {"repo": REPO, "number": number}, NO_ACCOUNT)
    await _call("close_issue", {"repo": REPO, "number": number}, AUTHOR)
