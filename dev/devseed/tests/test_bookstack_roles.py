"""The seed's BookStack Editors, every employee's role, get comment permissions added to theirs,
never in place of them, and only once (D4): BookStack replaces a role's whole list on update."""

from __future__ import annotations

import json

import httpx
import pytest

from coworkers_devseed.seeders.base import Changes
from coworkers_devseed.seeders.bookstack import COMMENT_PERMISSIONS, _editors_may_comment

EDITOR = ["page-view-all", "page-update-all", "comment-update-own"]


@pytest.mark.parametrize(
    ("has", "puts"),
    [
        (EDITOR, [sorted({*EDITOR, *COMMENT_PERMISSIONS})]),  # the rest is kept
        ([*EDITOR, *COMMENT_PERMISSIONS], []),  # already there: no write
    ],
)
def test_editors_get_comment_permissions_beside_their_own(
    has: list[str], puts: list[list[str]]
) -> None:
    sent: list[list[str]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/roles/2"
        if request.method == "PUT":
            sent.append(sorted(json.loads(request.content)["permissions"]))
        return httpx.Response(200, json={"id": 2, "permissions": has})

    with httpx.Client(base_url="http://wiki/api", transport=httpx.MockTransport(handle)) as http:
        _editors_may_comment(http, 2, Changes())
    assert sent == puts
