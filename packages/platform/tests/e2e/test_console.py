"""The web console against the real Mattermost (R16): people sign in through Mattermost's OAuth
provider, with the OAuth app the bootstrap part registered. The platform admin sees every run,
a scheduled one included, and opening another person's run is in its audit log; anyone else is
refused at sign-in (D41, M13)."""

from __future__ import annotations

import os
import re
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from e2e.conftest import ADMIN_LOGIN, ADMIN_PASSWORD, MEMBER, Platform
from e2e.driver import Person, sign_in
from fakes.rows import insert_run

from coworkers_platform.audit import for_run
from coworkers_platform.console.session import SESSION_COOKIE, STATE_COOKIE

pytestmark = [pytest.mark.mattermost, pytest.mark.asyncio(loop_scope="session")]


def _cookie(resp: httpx.Response, name: str) -> str | None:
    for header in resp.headers.get_list("set-cookie"):
        key, _, rest = header.partition("=")
        if key == name and "Max-Age=0" not in header:
            return rest.split(";")[0].strip('"')
    return None


async def _console_sign_in(platform: Platform, person: Person) -> tuple[httpx.Response, str | None]:
    """A browser's sign-in, step by step: the console sends it to Mattermost, where ``person``
    is signed in (Mattermost's session cookie), and Mattermost sends it back with a code. Returns
    the callback's response and the session cookie it set."""
    token = person.client.headers["Authorization"].removeprefix("Bearer ")
    async with httpx.AsyncClient(timeout=30) as browser:
        start = await browser.get(f"{platform.api_url}/console/sign-in")
        assert start.status_code == 303, start.text
        state_cookie = _cookie(start, STATE_COOKIE)
        authorize = await browser.get(
            start.headers["location"], headers={"Cookie": f"MMAUTHTOKEN={token}"}
        )
        assert authorize.status_code == 302, authorize.text  # trusted app: no consent screen
        back = authorize.headers["location"]
        assert back.startswith(f"{platform.api_url}/console/auth/callback?"), back
        assert parse_qs(urlsplit(back).query)["state"]
        callback = await browser.get(back, headers={"Cookie": f"{STATE_COOKIE}={state_cookie}"})
    return callback, _cookie(callback, SESSION_COOKIE)


async def test_admins_see_every_run_and_others_are_refused(platform: Platform) -> None:
    async with platform.pool.connection() as conn:
        theirs = await insert_run(conn, MEMBER, agent="e2e", team="eng-ingest", status="waiting")
        scheduled = await insert_run(conn, None, agent="e2e", team="eng-ingest", status="done")
    admin = await sign_in(os.environ["COWORKERS_TEST_MATTERMOST_URL"], ADMIN_LOGIN, ADMIN_PASSWORD)
    try:
        callback, session = await _console_sign_in(platform, admin)
        assert callback.status_code == 303 and session, callback.text
        async with httpx.AsyncClient(
            base_url=platform.api_url, headers={"Cookie": f"{SESSION_COOKIE}={session}"}
        ) as browser:
            listing = await browser.get("/console/")
            opened = await browser.get(f"/console/runs/{theirs}")
    finally:
        await admin.client.aclose()
    assert listing.status_code == 200
    shown = set(re.findall(r"/console/runs/([0-9a-f-]{36})", listing.text))
    assert {str(theirs), str(scheduled)} <= shown
    assert opened.status_code == 200 and MEMBER in opened.text
    async with platform.pool.connection() as conn:
        viewed = [e.body for e in await for_run(conn, theirs) if e.kind == "run_viewed"]
    assert viewed == [{"reader": ADMIN_LOGIN, "as": "platform admin", "via": "console"}]

    # The member, who isn't a platform admin, gets no session and sees nothing.
    refused, session = await _console_sign_in(platform, platform.member)
    assert refused.status_code == 403
    assert session is None
    assert str(theirs) not in refused.text and str(scheduled) not in refused.text
