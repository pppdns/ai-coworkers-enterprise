"""The bootstrap's BookStack part, against a stubbed BookStack: Editors, every employee's role,
get comment permissions added to theirs, never in place of them, and only once (D4)."""

from __future__ import annotations

import json

import httpx
import pytest

from coworkers_platform.connectors.bookstack import COMMENT_PERMISSIONS, editors_may_comment

EDITOR = ["page-view-all", "page-update-all", "comment-update-own"]


@pytest.mark.parametrize(
    ("has", "puts"),
    [
        (EDITOR, [sorted({*EDITOR, *COMMENT_PERMISSIONS})]),  # the rest is kept
        ([*EDITOR, *COMMENT_PERMISSIONS], []),  # already there: no write
    ],
)
async def test_editors_get_comment_permissions_beside_their_own(
    has: list[str], puts: list[list[str]]
) -> None:
    sent: list[list[str]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Token id:secret"
        if request.url.path == "/api/roles":
            roles = [{"id": 1, "display_name": "Admin"}, {"id": 2, "display_name": "Editor"}]
            return httpx.Response(200, json={"data": roles})
        assert request.url.path == "/api/roles/2"
        if request.method == "PUT":
            sent.append(sorted(json.loads(request.content)["permissions"]))
        return httpx.Response(200, json={"id": 2, "permissions": has})

    transport = httpx.MockTransport(handle)
    async with httpx.AsyncClient(base_url="http://wiki", transport=transport) as client:
        await editors_may_comment(client, "id:secret")
    assert sent == puts
