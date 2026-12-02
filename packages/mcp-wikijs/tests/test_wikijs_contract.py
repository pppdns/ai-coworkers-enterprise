"""Contract tests against the seeded Wiki.js (M36 layer check): the server's own access check
agrees with Wiki.js's, as the requester (M11, D4).

``tobias.brandt`` (Ingest) is in the ``Platform testers`` group, the only one that may read
``platform-tests/``; ``julia.becker`` (Sales) isn't. Pages are written only there
(``scripts/test-layer mcp-wikijs`` sets it up). Both are the development seed's people
(``dev/seed/people.yaml``).

Writes go as the agent's bot, signed in as itself (R15c): ``contract-bot`` is in that group too,
``contract-outsider-bot`` only in Staff (``COWORKERS_TEST_WIKIJS_BOTS``, made by the layer check).

The permission canary asks Wiki.js itself: signed in as each of a set of people inside and
outside the seed's restricted books and pages, it opens every seed page in Wiki.js's page view,
and the server's answer for that person must be the same, page by page.
"""

from __future__ import annotations

import json
import os
import random
import uuid
from typing import Any

import httpx
import pytest
from coworkers_mcp_wikijs import build_server
from fastmcp import Client
from fastmcp.exceptions import ToolError

pytestmark = pytest.mark.wikijs

MEMBER, OUTSIDER = "tobias.brandt", "julia.becker"
DOMAIN = "meterwise.example"  # the seed's: people's emails are <login>@<domain>
PASSWORD = "Seed-User-2026!"  # the seed's people's password (dev/devseed)
PLACE = "platform-tests"
BOT, OUTSIDER_BOT = "contract-bot", "contract-outsider-bot"
VPN = "it-help/vpn-setup-and-troubleshooting"  # a public page in the public book it-help


def _as(login: str, bot: str) -> dict[str, Any]:
    # The platform finds the person's Wiki.js email and sends it as act_as (D38).
    return {"act_as": f"{login}@{DOMAIN}", "requester": login, "agent": "contract-test", "bot": bot}


class _Spread(httpx.AsyncHTTPTransport):
    """Each request from another address: Wiki.js limits sign-ins per address, and the bots
    sign in on every run; the seed's Wiki.js trusts X-Forwarded-For (dev only)."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        address = f"10.{random.randint(0, 255)}.{random.randint(0, 255)}.3"  # noqa: S311
        request.headers["X-Forwarded-For"] = address
        return await super().handle_async_request(request)


def _server() -> Any:
    bots = json.loads(os.environ["COWORKERS_TEST_WIKIJS_BOTS"])
    return build_server(
        os.environ["COWORKERS_TEST_WIKIJS_URL"],
        os.environ["COWORKERS_TEST_WIKIJS_TOKEN"],
        public_group="Staff",
        bot_credentials={b: (e, p) for b, (e, p) in bots.items()},
        transport=_Spread(),
    )


async def _call(
    tool: str, args: dict[str, Any], login: str, server: Any = None, bot: str = BOT
) -> Any:
    async with Client(server or _server()) as client:
        result = await client.call_tool(tool, args, meta=_as(login, bot))
    content = result.structured_content or {}
    return content.get("result", content)


def _admin(query: str, **variables: Any) -> dict[str, Any]:
    resp = httpx.post(
        os.environ["COWORKERS_TEST_WIKIJS_URL"] + "/graphql",
        json={"query": query, "variables": variables},
        headers={"Authorization": f"Bearer {os.environ['COWORKERS_TEST_WIKIJS_TOKEN']}"},
        timeout=30,
    )
    resp.raise_for_status()
    body = resp.json()
    assert not body.get("errors"), body["errors"]
    return body["data"]


async def test_a_page_in_a_restricted_place_as_a_member_and_as_an_outsider() -> None:
    token = uuid.uuid4().hex[:10]
    path = f"{PLACE}/contract-{token}"
    server = _server()  # one, so the bots sign in once: Wiki.js limits sign-ins
    created = await _call(
        "create_page",
        {"name": f"Contract {token}", "markdown": f"Canary {token}.", "path": path},
        MEMBER,
        server,
    )
    page = created["id"]
    assert (created["path"], created["audience"]) == (path, "restricted")

    got = await _call("get_page", {"page_id": page}, MEMBER)
    assert f"Canary {token}" in got["text"]
    assert "for @tobias.brandt via the agent contract-test" in got["text"]
    updated = await _call(
        "update_page",
        {"page_id": page, "markdown": f"Canary {token}, edited.", "summary_of_change": "edit"},
        MEMBER,
        server,
    )
    assert updated["id"] == page
    single = _admin(
        "query($id:Int!){pages{single(id:$id){content isPublished authorId creatorId}}}", id=page
    )["pages"]["single"]
    assert f"Canary {token}, edited." in single["content"] and single["isPublished"]
    found = _admin("query($q:String!){users{search(query:$q){id email}}}", q=f"{BOT}@{DOMAIN}")
    [bot] = [u["id"] for u in found["users"]["search"] if u["email"] == f"{BOT}@{DOMAIN}"]
    assert (single["creatorId"], single["authorId"]) == (bot, bot)  # the bot wrote it (R15c)
    await _call("comment_on_page", {"page_id": page, "text": f"Checked {token}."}, MEMBER, server)
    comments = _admin(
        'query($p:String!){comments{list(locale:"en",path:$p){content authorId}}}', p=path
    )["comments"]["list"]
    assert [c["authorId"] for c in comments if f"Checked {token}." in c["content"]] == [bot]
    # The requester may, the bot may not: Wiki.js refuses the bot, and nothing is written.
    with pytest.raises(ToolError, match=f"Wiki.js refused the bot {OUTSIDER_BOT}: .*not author"):
        await _call("comment_on_page", {"page_id": page, "text": "x"}, MEMBER, server, OUTSIDER_BOT)

    with pytest.raises(ToolError, match="can't see it"):
        await _call("get_page", {"page_id": page}, OUTSIDER)
    with pytest.raises(ToolError, match="may not add pages"):
        await _call("create_page", {"name": "x", "markdown": "x", "path": f"{PLACE}/x"}, OUTSIDER)
    with pytest.raises(ToolError, match="can't see it"):
        await _call("comment_on_page", {"page_id": page, "text": "x"}, OUTSIDER)


async def test_public_pages_for_everyone_and_the_confidential_book_for_no_one_else() -> None:
    found = await _call("search", {"query": "VPN troubleshooting"}, OUTSIDER)
    vpn = [p for p in found if p["path"] == VPN]
    assert vpn and vpn[0]["audience"] == "public"
    assert vpn[0]["url"].endswith(f"/{VPN}")
    # Every word together finds nothing here; the fallback still finds the page.
    long = await _call("search", {"query": "VPN quarterly zebra"}, OUTSIDER)
    assert VPN in [p["path"] for p in long]

    pages = _admin("{pages{list{id path}}}")["pages"]["list"]
    secret = next(p for p in pages if p["path"].startswith("people-ops-confidential/"))
    with pytest.raises(ToolError, match="can't see it"):
        await _call("get_page", {"page_id": secret["id"]}, OUTSIDER)


async def test_an_unknown_login_has_no_account() -> None:
    with pytest.raises(ToolError, match=r"no Wiki\.js account"):
        await _call("search", {"query": "vpn"}, "no.such.person")


def _people() -> list[str]:
    """One member of each restricted audience, someone in Staff alone, and the outsider."""
    members: dict[str, set[str]] = {}
    for g in _admin("{groups{list{id name}}}")["groups"]["list"]:
        if g["name"] == "Staff" or g["name"].startswith("audience-"):
            one = _admin("query($id:Int!){groups{single(id:$id){users{email}}}}", id=g["id"])
            members[g["name"]] = {
                u["email"].split("@")[0] for u in one["groups"]["single"]["users"] or []
            }
    staff = members.pop("Staff", set())
    picked = {OUTSIDER} | {min(m) for m in members.values() if m}
    staff_only = staff - set().union(*members.values())
    return sorted(picked | ({min(staff_only)} if staff_only else set()))


def _wiki_lets(client: httpx.Client, login: str, paths: list[str]) -> dict[str, bool]:
    """Wiki.js's own page view, signed in as the person: 200 opens it, 403 doesn't."""
    # Wiki.js limits sign-ins per address; the seed's Wiki.js trusts X-Forwarded-For (dev only).
    address = f"10.{random.randint(0, 255)}.{random.randint(0, 255)}.2"  # noqa: S311
    resp = client.post(
        "/graphql",
        headers={"X-Forwarded-For": address},
        json={
            "query": "mutation($u:String!,$p:String!){authentication{login(username:$u,"
            'password:$p,strategy:"local"){jwt}}}',
            "variables": {"u": f"{login}@{DOMAIN}", "p": PASSWORD},
        },
    )
    jwt = resp.json()["data"]["authentication"]["login"]["jwt"]
    assert jwt, f"{login} couldn't sign in to Wiki.js"
    client.cookies.set("jwt", jwt)
    out = {}
    for path in paths:
        status = client.get(f"/{path}").status_code
        assert status in (200, 403), (login, path, status)
        out[path] = status == 200
    return out


async def test_the_servers_answer_is_wikijs_own_for_every_seed_page() -> None:
    pages = [
        p for p in _admin("{pages{list{id path}}}")["pages"]["list"]
        if not p["path"].startswith(f"{PLACE}/")
    ]  # fmt: skip
    people = _people()
    assert len(people) >= 3, people
    server = _server()
    mismatches, answers = [], set()
    with httpx.Client(base_url=os.environ["COWORKERS_TEST_WIKIJS_URL"], timeout=30) as client:
        for login in people:
            wiki = _wiki_lets(client, login, [p["path"] for p in pages])
            for p in pages:
                try:
                    await _call("get_page", {"page_id": p["id"]}, login, server)
                    ours = True
                except ToolError:
                    ours = False
                if ours != wiki[p["path"]]:
                    mismatches.append(
                        (login, p["path"], "server", ours, "Wiki.js", wiki[p["path"]])
                    )
                answers.add(ours)
    assert not mismatches, mismatches
    assert answers == {True, False}  # both kinds of answer were asked about
