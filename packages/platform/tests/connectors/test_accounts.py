"""A person's account in each tool (D38): the override, then the same login where a connector
matches by login, else the one account with their chat account's email. No match is no account,
never the chat login, which in that tool may be someone else's."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

import httpx
import pytest

from coworkers_platform import connectors
from coworkers_platform.connectors.accounts import ToolAccounts
from coworkers_platform.connectors.base import Found
from coworkers_platform.identity import AccountError

# The chat tool knows sam.lee and ana.ruiz; their emails find them in the other tools.
EMAILS = {"sam.lee": "sam@corp.example", "ana.ruiz": "ana@corp.example"}


def _mattermost(request: httpx.Request) -> httpx.Response:
    login = request.url.path.rsplit("/", 1)[-1]
    if login not in EMAILS:
        return httpx.Response(404)
    return httpx.Response(200, json={"username": login, "email": EMAILS[login]})


def _redmine(request: httpx.Request) -> httpx.Response:
    # Redmine's `name` filter also matches logins and names: ana.ruiz's login is sam's email
    # prefix, and only an exact email may count. Someone else holds the login "sam.lee".
    users = [
        {"login": "slee", "mail": "SAM@corp.example"},
        {"login": "sam.lee", "mail": "other@corp.example"},
        {"login": "sam", "mail": "sam@corp.example.old"},
    ]
    return httpx.Response(200, json={"users": users})


def _gitea(request: httpx.Request) -> httpx.Response:
    q = request.url.params["q"]
    ok = {"primary": True, "verified": True}
    if q == "ana@corp.example":  # two users claim it: nobody is picked
        rows = [{"email": q, "username": "ana1"} | ok, {"email": q, "username": "ana2"} | ok]
    else:
        rows = [
            {"email": "sam@corp.example", "username": "sam-git"} | ok,
            # Others added sam's address to their own accounts, unverified or as a second one.
            {
                "email": "sam@corp.example",
                "username": "mallory",
                "primary": True,
                "verified": False,
            },
            {"email": "sam@corp.example", "username": "eve", "primary": False, "verified": True},
        ]
    return httpx.Response(200, json=rows)


def _bookstack(request: httpx.Request) -> httpx.Response:
    if request.url.params.get("filter[email]") == "ana@corp.example":
        return httpx.Response(200, text="<html>maintenance</html>")  # not the API's JSON
    return httpx.Response(500)  # down


def _accounts(**settings: dict[str, Any]) -> tuple[ToolAccounts, list[str]]:
    asked: list[str] = []
    handlers = {
        "mattermost": _mattermost,
        "redmine": _redmine,
        "gitea": _gitea,
        "bookstack": _bookstack,
    }

    def client(name: str) -> httpx.AsyncClient:
        def handle(request: httpx.Request) -> httpx.Response:
            asked.append(name)
            return handlers[name](request)

        return httpx.AsyncClient(base_url="http://x", transport=httpx.MockTransport(handle))

    enabled = {
        name: connectors.BY_NAME[name].settings(
            enabled=True, url="http://x", team="t", **settings.get(name, {})
        )
        for name in handlers
    }
    return ToolAccounts(connectors.BY_NAME, enabled, {n: client(n) for n in handlers}), asked


@pytest.mark.parametrize(
    ("connector", "login", "settings", "account"),
    [
        ("mattermost", "sam.lee", {}, "sam.lee"),  # the chat login is the chat account
        ("redmine", "sam.lee", {}, "slee"),  # by email, any case; not the other "sam.lee"
        ("gitea", "sam.lee", {}, "sam-git"),
        ("gitea", "ana.ruiz", {}, None),  # two accounts with her email: neither
        ("redmine", "nobody", {}, None),  # no chat account, so no email to find them by
        ("redmine", "sam.lee", {"redmine": {"accounts": {"sam.lee": "s.lee"}}}, "s.lee"),
        ("redmine", "sam.lee", {"redmine": {"match_by": "login"}}, "sam.lee"),
        # The chat login is the person: an override can't make chat read as someone else.
        ("mattermost", "sam.lee", {"mattermost": {"accounts": {"sam.lee": "ana.ruiz"}}}, "sam.lee"),
        # slee belongs to whoever the override names: nobody else gets it by email.
        ("redmine", "sam.lee", {"redmine": {"accounts": {"ana.ruiz": "slee"}}}, None),
        (
            "bookstack",
            "nobody",
            {"bookstack": {"accounts": {"nobody": "n@x.example"}}},
            "n@x.example",
        ),
    ],
)
async def test_a_persons_account_in_each_tool(
    connector: str, login: str, settings: dict[str, Any], account: str | None
) -> None:
    accounts, _ = _accounts(**settings)
    assert await accounts.account(connector, login) == account


@pytest.mark.parametrize("login", ["sam.lee", "ana.ruiz"])  # an HTTP error, a page not JSON
async def test_a_tool_that_doesnt_answer_is_an_error_not_no_account(login: str) -> None:
    accounts, _ = _accounts()
    with pytest.raises(AccountError):
        await accounts.account("bookstack", login)


async def test_answers_are_kept_for_a_while() -> None:
    now = [0.0]
    accounts, asked = _accounts()
    accounts._clock = lambda: now[0]
    await accounts.account("gitea", "sam.lee")
    await accounts.account("gitea", "sam.lee")
    assert asked == ["mattermost", "gitea"]
    now[0] += 61
    await accounts.account("gitea", "sam.lee")
    assert asked == ["mattermost", "gitea", "mattermost", "gitea"]


GROUPS = {"bot_groups": {"standup-it": ["it"]}, "account_email": "coworkers@corp.example"}
BOT_EMAIL = "standup-it@corp.example"


@dataclass
class Bots:
    """The tool's side of bots' accounts: what it finds for the bot's login."""

    found: Found | None
    asked: list[tuple[str, str]] = field(default_factory=list)

    def __call__(self, client: httpx.AsyncClient) -> Bots:
        return self

    async def find(self, login: str, email: str) -> Found | None:
        self.asked.append((login, email))
        return self.found


@pytest.mark.parametrize(
    ("connector", "settings", "found", "account"),
    [
        ("mattermost", {}, None, "standup-it"),  # the chat bot itself
        ("redmine", GROUPS, Found("7", BOT_EMAIL, True), "standup-it"),  # the one it made
        ("redmine", {}, Found("7", BOT_EMAIL, True), None),  # BOT_GROUPS doesn't name it
        # Not made yet, or with its login now someone else's, even with the bot's email (D38).
        ("redmine", GROUPS, None, None),
        ("redmine", GROUPS, Found("8", BOT_EMAIL, True), None),
        ("redmine", GROUPS, Found("7", BOT_EMAIL, False), None),  # disabled
        (
            "redmine",
            GROUPS | {"accounts": {"standup-it": "svc-it"}},
            Found("7", "svc-it@corp.example", True),
            "svc-it",
        ),
        # BookStack and Wiki.js know accounts by email: the shared account's domain.
        ("bookstack", GROUPS, Found("7", BOT_EMAIL, True), BOT_EMAIL),
    ],
)
async def test_a_bots_own_account_in_each_tool(
    connector: str, settings: dict[str, Any], found: Found | None, account: str | None
) -> None:
    bots = Bots(found)
    accounts, _ = _accounts(**{connector: settings})
    accounts._connectors = {
        n: replace(c, bots=bots if c.bots else None) for n, c in connectors.BY_NAME.items()
    }

    async def made(connector: str) -> dict[str, str]:
        return {"standup-it": "7"}  # the account the bootstrap made, by its id in the tool

    accounts._made = made
    assert await accounts.bot_account(connector, "standup-it") == account
    assert await accounts.bot_account(connector, "standup-it") == account
    assert len(bots.asked) <= 1  # kept a while, like people's
