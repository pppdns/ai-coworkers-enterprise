"""Contract tests against the seeded BookStack (M36 layer check): the server's own permission
check agrees with BookStack's, as the requester (M11, D4).

``lena.rossi`` has the ``Platform testers`` role, the only one that may read the ``Platform
tests`` book; ``ada.tanaka`` (Sales) has only Editor. Pages are written only in that book.
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import httpx
import pytest
from coworkers_mcp_bookstack import build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

pytestmark = pytest.mark.bookstack


def _as(login: str) -> dict[str, Any]:
    return {"act_as": login, "agent": "contract-test", "run_id": "t"}


async def _call(tool: str, args: dict[str, Any], login: str) -> Any:
    server = build_server(
        os.environ["COWORKERS_TEST_BOOKSTACK_URL"],
        os.environ["COWORKERS_TEST_BOOKSTACK_TOKEN"],
        email_domain="foo.example",  # the seed's
    )
    async with Client(server) as client:
        result = await client.call_tool(tool, args, meta=_as(login))
    content = result.structured_content or {}
    return content.get("result", content)


def _admin(path: str) -> Any:
    headers = {"Authorization": f"Token {os.environ['COWORKERS_TEST_BOOKSTACK_TOKEN']}"}
    resp = httpx.get(
        os.environ["COWORKERS_TEST_BOOKSTACK_URL"] + "/api" + path, headers=headers, timeout=20
    )
    resp.raise_for_status()
    return resp.json()


async def test_a_page_in_a_restricted_book_as_a_member_and_as_an_outsider() -> None:
    token = uuid.uuid4().hex[:10]
    book = int(os.environ["COWORKERS_TEST_BOOKSTACK_BOOK"])
    created = await _call(
        "create_page",
        {"name": f"Contract {token}", "markdown": f"Canary {token}.", "book_id": book},
        "lena.rossi",
    )
    page = created["id"]
    assert created["audience"] == "restricted"
    assert _admin(f"/pages/{page}")["owned_by"] != 1  # the requester owns it, not the account

    got = await _call("get_page", {"page_id": page}, "lena.rossi")
    assert f"Canary {token}" in got["text"]
    updated = await _call(
        "update_page",
        {"page_id": page, "markdown": f"Canary {token}, edited.", "summary_of_change": "edit"},
        "lena.rossi",
    )
    assert updated["id"] == page
    # Editors may comment once the bootstrap has run; the account comments for Lena (D4).
    await _call("comment_on_page", {"page_id": page, "text": f"Checked {token}."}, "lena.rossi")
    [comment] = _admin(f"/comments?filter[commentable_type]=page&filter[commentable_id]={page}")[
        "data"
    ]
    assert f"Checked {token}." in _admin(f"/comments/{comment['id']}")["html"]

    with pytest.raises(ToolError, match="can't see it"):
        await _call("get_page", {"page_id": page}, "ada.tanaka")
    with pytest.raises(ToolError, match="may not add pages"):
        await _call("create_page", {"name": "x", "markdown": "x", "book_id": book}, "ada.tanaka")
    with pytest.raises(ToolError, match="can't see it"):
        await _call("comment_on_page", {"page_id": page, "text": "x"}, "ada.tanaka")


async def test_public_pages_for_everyone_and_the_confidential_book_for_no_one_else() -> None:
    found = await _call("search", {"query": "VPN troubleshooting"}, "ada.tanaka")
    vpn = [p for p in found if p["name"] == "VPN troubleshooting"]
    assert vpn and vpn[0]["audience"] == "public"
    assert vpn[0]["url"].endswith("/books/it/page/vpn-troubleshooting")
    # Every word together finds nothing here; the fallback still finds the page.
    long = await _call("search", {"query": "VPN quarterly zebra"}, "ada.tanaka")
    assert "VPN troubleshooting" in [p["name"] for p in long]

    # Only that access is refused; the book's content is never read or copied (H6).
    books = _admin("/books?filter[slug]=people-ops-confidential")["data"]
    pages = _admin(f"/pages?filter[book_id]={books[0]['id']}&count=1")["data"]
    with pytest.raises(ToolError, match="can't see it"):
        await _call("get_page", {"page_id": pages[0]["id"]}, "ada.tanaka")


async def test_an_unknown_login_has_no_account() -> None:
    with pytest.raises(ToolError, match="no BookStack account"):
        await _call("search", {"query": "vpn"}, "no.such.person")
