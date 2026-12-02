"""The directory (D33): people's teams from Redmine's groups, each person found by their own
Redmine account (D38), and a wrong ``COWORKERS_DIRECTORY`` stopping the start."""

from __future__ import annotations

import httpx
import pytest

from coworkers_platform import connectors
from coworkers_platform.connectors.redmine import RedmineDirectory
from coworkers_platform.identity import AccountError, DirectoryError

USERS = {"slee": 7, "ana": 8, "sam.lee": 9}  # "sam.lee" in Redmine is someone else
# Others the name filter matches for "ana" (part of their names), ahead of her: she's on page 3.
CROWD = [{"id": 100 + i, "login": f"hanah{i}"} for i in range(230)]
GROUPS = {7: ["eng-billing", "on-call"], 8: ["support"], 9: ["leadership"]}


class Mapped:
    """sam.lee's Redmine account is slee; bo has none; cy's can't be looked up."""

    async def account(self, connector: str, login: str) -> str | None:
        if login == "cy":
            raise AccountError("Mattermost didn't answer")
        return {"sam.lee": "slee", "ana": "ana"}.get(login)

    async def bot_account(self, connector: str, bot: str) -> str | None:
        return None


def _redmine(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/users.json":
        name = request.url.params["name"]
        # The name filter matches parts of logins too; only an exact login counts.
        found = [{"id": i, "login": login} for login, i in USERS.items() if name in login]
        if name == "ana":
            found = [*CROWD, *found]
        offset, limit = int(request.url.params["offset"]), int(request.url.params["limit"])
        page = found[offset : offset + limit]
        return httpx.Response(200, json={"users": page, "total_count": len(found)})
    user_id = int(request.url.path.removeprefix("/users/").removesuffix(".json"))
    groups = [{"id": 1, "name": g} for g in GROUPS[user_id]]
    return httpx.Response(200, json={"user": {"id": user_id, "groups": groups}})


def _directory(handler=_redmine) -> RedmineDirectory:
    client = httpx.AsyncClient(base_url="http://redmine", transport=httpx.MockTransport(handler))
    return RedmineDirectory(client, Mapped())


@pytest.mark.parametrize(
    ("login", "teams"),
    [
        ("sam.lee", {"eng-billing", "on-call"}),  # by his own account, not Redmine's "sam.lee"
        ("ana", {"support"}),  # found on the third page of the name filter
        ("bo", set()),  # no Redmine account
    ],
)
async def test_teams_are_the_persons_redmine_groups(login: str, teams: set[str]) -> None:
    assert await _directory().teams_of(login) == teams


@pytest.mark.parametrize("login", ["cy", "sam.lee"])
async def test_a_directory_that_cant_be_read_is_an_error_not_no_teams(login: str) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    def garbled(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>maintenance</html>")

    for handler in (down, garbled):
        with pytest.raises(DirectoryError):
            await _directory(handler).teams_of(login)


@pytest.mark.parametrize(
    ("name", "enabled", "error"),
    [
        (None, set(), None),  # the team file
        ("redmine", {"redmine"}, None),
        ("redmine", set(), "isn't enabled"),
        ("gitea", {"gitea"}, "can't be the directory"),
        ("ldap", set(), "can't be the directory"),
    ],
)
def test_the_directory_setting_is_checked_at_start(
    name: str | None, enabled: set[str], error: str | None
) -> None:
    on = {n: connectors.BY_NAME[n].settings(enabled=True, url="http://x") for n in enabled}
    if error is None:
        connectors.check_directory(name, on)
    else:
        with pytest.raises(connectors.ConnectorConfigError, match=error):
            connectors.check_directory(name, on)
