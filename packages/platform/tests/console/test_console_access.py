"""Who gets into the web console (R16, D41): platform admins only, signed in through the chat
tool. Nobody else sees a run, a login or an ID; an admin sees every run, and opening another
person's run is in its audit log (M13). The agents, connectors and policy pages show no secret
(D13). The chat tool is the fake sign-in (M37)."""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import pytest_asyncio
from fakes.rows import insert_run
from fastapi import FastAPI
from psycopg_pool import AsyncConnectionPool
from pydantic import SecretStr

from coworkers_platform import connectors
from coworkers_platform.audit import for_run
from coworkers_platform.chat import FakeSignIn, SignIn
from coworkers_platform.console import create_console
from coworkers_platform.console.session import SESSION_COOKIE, STATE_COOKIE, seal
from coworkers_platform.management import list_specs
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings

KEY = "k" * 64
CONFIG = Path(__file__).parents[4] / "agents"
PAGES = ("/console/", f"/console/runs/{uuid.uuid7()}", "/console/agents", "/console/connectors")
PAGES += ("/console/policy",)
ADMIN, PERSON = "admin", "carol.wu"


def _settings(db_url: str = "postgresql://unused/none", **more: Any) -> Settings:
    return Settings(
        database_url=SecretStr(db_url),
        platform_admins=[ADMIN],
        console_url="http://testserver",
        console_key=SecretStr(KEY),
        config_dir=CONFIG,
        **more,
    )


def _cookies(resp: httpx.Response) -> dict[str, str]:
    """The cookies a response sets (a deleted one as ""). Read by hand: httpx's jar keeps no
    cookie for a host without a dot."""
    out = {}
    for header in resp.headers.get_list("set-cookie"):
        name, _, rest = header.partition("=")
        out[name] = (
            ""
            if "Max-Age=0" in header or "expires=Thu, 01 Jan 1970" in header
            else rest.split(";")[0].strip('"')
        )
    return out


class Browser:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client
        self.jar: dict[str, str] = {}

    async def get(self, path: str, **headers: str) -> httpx.Response:
        resp = await self.client.get(path, headers={**headers, **self._cookie()})
        self.jar.update(_cookies(resp))
        return resp

    async def post(self, path: str) -> httpx.Response:
        resp = await self.client.post(path, headers=self._cookie())
        self.jar.update(_cookies(resp))
        return resp

    def _cookie(self) -> dict[str, str]:
        jar = {k: v for k, v in self.jar.items() if v}
        return {"Cookie": "; ".join(f"{k}={v}" for k, v in jar.items())} if jar else {}

    async def sign_in(self, code: str) -> httpx.Response:
        """Start a sign-in, then come back from the chat tool with ``code``."""
        start = await self.get("/console/sign-in")
        state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
        return await self.get(f"/console/auth/callback?code={code}&state={state}")


async def _browser(
    settings: Settings, pool: Any, sign_in: SignIn | None, enabled: connectors.Enabled | None = None
) -> AsyncIterator[Browser]:
    async def load() -> SignIn | None:
        return sign_in

    app = FastAPI()
    app.mount("/console", create_console(settings, pool, load, enabled or {}))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield Browser(client)


@pytest_asyncio.fixture
async def browser() -> AsyncIterator[Browser]:
    """A console with no database behind it: for the cases refused before any read."""
    fake = FakeSignIn({"admin-code": ADMIN, "person-code": PERSON, "bot-code": None})
    pool = AsyncConnectionPool("postgresql://unused/none", open=False)
    async for b in _browser(_settings(), pool, fake):
        yield b


@pytest.mark.parametrize(
    ("cookie", "headers", "status", "location"),
    [
        (None, {}, 303, "/console/sign-in"),  # never signed in
        (None, {"HX-Request": "true"}, 204, None),  # htmx is told to go, not given a page
        (seal(KEY, "session", ADMIN, 60) + "0", {}, 303, "/console/sign-in"),  # tampered
        (seal(KEY, "session", ADMIN, 60, now=0), {}, 303, "/console/sign-in"),  # expired
        (seal("other" * 13, "session", ADMIN, 60), {}, 303, "/console/sign-in"),  # another key
        (seal(KEY, "state", ADMIN, 60), {}, 303, "/console/sign-in"),  # a state isn't a session
        (seal(KEY, "session", PERSON, 60), {}, 403, None),  # signed in, not an admin
    ],
    ids=["none", "htmx", "tampered", "expired", "other-key", "state", "not-admin"],
)
async def test_only_an_admins_session_opens_the_console(
    browser: Browser, cookie: str | None, headers: dict[str, str], status: int, location: str | None
) -> None:
    if cookie:
        browser.jar[SESSION_COOKIE] = cookie
    for path in PAGES:
        resp = await browser.get(path, **headers)
        assert resp.status_code == status, path
        assert resp.headers.get("location") == location
        if status == 204:
            assert resp.headers["HX-Redirect"] == "/console/sign-in"
        assert "<table" not in resp.text  # no runs, logins or IDs


@pytest.mark.parametrize(
    ("code", "same_state", "status"),
    [
        ("admin-code", True, 303),  # an admin: in
        ("person-code", True, 403),  # anyone else: refused, no session
        ("bot-code", True, 403),  # a bot's account, or a code the chat tool refused
        ("admin-code", False, 400),  # a callback this browser didn't start (login CSRF)
    ],
)
async def test_sign_in_gives_a_session_to_admins_only(
    browser: Browser, code: str, same_state: bool, status: int
) -> None:
    start = await browser.get("/console/sign-in")
    assert start.status_code == 303
    to = urlsplit(start.headers["location"])
    query = parse_qs(to.query)
    assert to.netloc == "chat.test"
    assert query["redirect_uri"] == ["http://testserver/console/auth/callback"]
    state = query["state"][0] if same_state else "forged"
    resp = await browser.get(f"/console/auth/callback?code={code}&state={state}")
    assert resp.status_code == status
    assert bool(browser.jar.get(SESSION_COOKIE)) is (status == 303)
    if status == 303:
        assert resp.headers["location"] == "/console/"
        assert not browser.jar.get(STATE_COOKIE)  # the state is used once
        assert "HttpOnly" in resp.headers["set-cookie"]
        assert "default-src 'self'" in resp.headers["content-security-policy"]
        signed_out = await browser.post("/console/sign-out")
        assert signed_out.status_code == 303
        assert (await browser.get("/console/")).status_code == 303


async def test_the_console_waits_for_the_chat_tools_sign_in() -> None:
    pool = AsyncConnectionPool("postgresql://unused/none", open=False)
    async for b in _browser(_settings(), pool, None):
        assert (await b.get("/console/sign-in")).status_code == 503


@pytest.mark.db
async def test_an_admin_sees_every_run_and_opening_one_is_logged(db_url: str) -> None:
    async with AsyncConnectionPool(db_url, open=False) as pool:
        async with pool.connection() as conn:
            mine = await insert_run(conn, ADMIN)
            theirs = await insert_run(conn, PERSON, status="waiting")
            scheduled = await insert_run(conn, None, agent="standup", status="done")
        fake = FakeSignIn({"a": ADMIN, "p": PERSON})
        async for b in _browser(_settings(db_url), pool, fake):
            await b.sign_in("a")
            listing = await b.get("/console/")
            waiting = await b.get("/console/?status=waiting", **{"HX-Request": "true"})
            # Back to a filtered list: htmx restores it from the server, and needs the whole page.
            restored = await b.get(
                "/console/?status=waiting",
                **{"HX-Request": "true", "HX-History-Restore-Request": "true"},
            )
            for run_id in (theirs, scheduled, mine, uuid.uuid7()):
                await b.get(f"/console/runs/{run_id}")
            other = await b.get(f"/console/runs/{theirs}")
            unknown = await b.get(f"/console/runs/{uuid.uuid7()}")
            # Someone else signs in: refused, and their page shows none of it.
            person = Browser(b.client)
            refused = await person.sign_in("p")
        async with pool.connection() as conn:
            viewed = {
                run_id: [
                    (e.body["reader"], e.body["via"])
                    for e in await for_run(conn, run_id)
                    if e.kind == "run_viewed"
                ]
                for run_id in (mine, theirs, scheduled)
            }
    assert listing.status_code == 200
    shown = set(re.findall(r"/console/runs/([0-9a-f-]{36})", listing.text))
    assert shown == {str(mine), str(theirs), str(scheduled)}
    assert set(re.findall(r"/console/runs/([0-9a-f-]{36})", waiting.text)) == {str(theirs)}
    assert "<html" not in waiting.text  # the table alone, for htmx
    assert "<html" in restored.text and 'name="status"' in restored.text
    assert other.status_code == 200
    assert unknown.status_code == 404
    # Another person's run and a scheduled one are logged, each time; the admin's own isn't.
    assert viewed == {mine: [], theirs: [(ADMIN, "console")] * 2, scheduled: [(ADMIN, "console")]}
    assert refused.status_code == 403
    assert not person.jar.get(SESSION_COOKIE)
    for run_id in (mine, theirs, scheduled):
        assert str(run_id) not in refused.text


@pytest.mark.db
async def test_the_agents_connectors_and_policy_pages_show_no_secret(db_url: str) -> None:
    password, token, console_secret = (f"canary-{n}-{uuid.uuid4().hex}" for n in "ptc")
    secrets_key = os.urandom(32).hex()
    mattermost, redmine, gitea, github = (
        connectors.BY_NAME[n] for n in ("mattermost", "redmine", "gitea", "github")
    )
    shared = {"enabled": True, "admin_login": "sysadmin", "admin_password": SecretStr(password)}
    enabled = {
        "mattermost": mattermost.settings(**shared, url="http://mm:8065", team="t"),
        "redmine": redmine.settings(
            **shared, url=f"http://svc:{password}@redmine:3000", bot_groups={"standup-it": ["it"]}
        ),
        "gitea": gitea.settings(**shared, url="http://gitea:3000"),  # no credential yet
        # A hosted tool's keys: the platform's app and a bot's (R19); no credential yet either.
        "github": github.settings(
            enabled=True,
            org="acme",
            app_id="11",
            app_key=SecretStr(password),
            bot_apps=SecretStr(
                f'{{"triage-bot": {{"app_id": "21", "private_key": "{password}"}}}}'
            ),
        ),
    }
    store = SecretsStore(secrets_key)
    async with AsyncConnectionPool(db_url, open=False) as pool:
        async with pool.connection() as conn:
            for c in (mattermost, redmine):
                await store.put(conn, c.secret, token, kind="api_key")
            await store.put(conn, "mattermost.console_secret", console_secret, kind="secret")
        settings = _settings(db_url, secrets_key=SecretStr(secrets_key))
        async for b in _browser(settings, pool, FakeSignIn({"a": ADMIN}), enabled):
            await b.sign_in("a")
            pages = {path: await b.get(path) for path in PAGES[2:]}
    for path, resp in pages.items():
        assert resp.status_code == 200, path
        for secret in (password, token, console_secret, secrets_key, KEY):
            assert secret not in resp.text, path
    # The agents are resolved against the connectors that are set up, as the api does: one that
    # needs Gitea, enabled but without a credential, is off.
    rows = re.findall(r"<tr>\s*<td>(.*?)</tr>", pages["/console/agents"].text, re.DOTALL)
    shown = {
        (bot, 'class="status failed"' in row)
        for row in rows
        for bot in re.findall(r"<code>([^<]+)</code>", row)[:1]
    }
    ready = connectors.catalog({"mattermost", "redmine"})
    assert shown == {(s.bot, s.off is not None) for s in list_specs(CONFIG, ready)}
    assert any(off for _, off in shown)
