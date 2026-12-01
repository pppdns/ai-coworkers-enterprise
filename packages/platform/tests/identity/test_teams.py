"""Team lookup (H4, D33): membership of the run's team from any directory, one team per person in
the team file, nobody's a member without one, and the development seed's file loads."""

from pathlib import Path

import pytest
import yaml

from coworkers_platform.identity import Principal, TeamFileDirectory, is_member, team_directory
from coworkers_platform.management import SpecError, load_teams

SEED_TEAM_FILE = Path(__file__).parents[4] / "dev" / "team-file.yaml"
TEAMS = {
    "version": 1,
    "teams": {
        "eng-platform": {"name": "A", "department": "E", "members": ["alice"]},
        "sales": {"name": "S", "department": "S", "members": ["bob"]},
    },
}


class InTwo:
    """A directory where carol is in two teams, as a group-based one allows."""

    async def teams_of(self, login: str) -> frozenset[str]:
        return frozenset({"sales", "eng-platform"} if login == "carol" else ())

    async def aclose(self) -> None:
        pass


@pytest.mark.parametrize(
    ("requester", "has_file", "member"),
    [
        ("alice", True, True),  # in the agent's team
        ("bob", True, False),  # in another team
        ("admin", True, False),  # in no team
        (None, True, True),  # a scheduled run stands in for its team (M8)
        ("alice", False, False),  # no team file and no directory: nobody's a member (D33)
    ],
)
async def test_membership_of_the_runs_team(
    tmp_path: Path, requester: str | None, has_file: bool, member: bool
) -> None:
    (tmp_path / "teams.yaml").write_text(yaml.safe_dump(TEAMS))
    directory = TeamFileDirectory(tmp_path / "teams.yaml" if has_file else None)
    assert await is_member(Principal(requester, "triage", "eng-platform"), directory) is member


async def test_a_member_of_several_teams_is_a_member_of_each() -> None:
    for team in ("sales", "eng-platform"):
        assert await is_member(Principal("carol", "a", team), InTwo())
    assert not await is_member(Principal("carol", "a", "legal"), InTwo())


@pytest.mark.parametrize(
    "teams",
    [
        {
            "a": {"name": "A", "department": "D", "members": ["x"]},
            "b": {"name": "B", "department": "D", "members": ["x"]},
        },  # one person, two teams
        {"Not A Slug": {"name": "A", "department": "D", "members": []}},
        {"a": {"name": "A", "department": "D", "members": [], "lead": "x"}},  # unknown field
        None,  # a folder, not a file: unreadable fails like a broken file
    ],
)
def test_a_bad_team_file_is_refused(tmp_path: Path, teams: dict | None) -> None:
    path = tmp_path / "teams.yaml"
    if teams is None:
        path.mkdir()
    else:
        path.write_text(yaml.safe_dump({"version": 1, "teams": teams}))
    with pytest.raises(SpecError):
        load_teams(path)


def test_the_seeds_team_file_loads() -> None:
    directory = team_directory(SEED_TEAM_FILE)
    assert directory.team_of("olivia.marsh") == "eng-billing"  # the seed's (scripts/seed teams)
    assert directory.team_of("admin") is None
