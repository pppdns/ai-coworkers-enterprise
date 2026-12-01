"""Team lookup (H4): one team per person, from the frozen team file; the repo's file loads."""

from pathlib import Path

import pytest
import yaml

from coworkers_platform.identity import Principal, TeamDirectory, team_directory
from coworkers_platform.management import SpecError, TeamFile, load_teams

REPO_CONFIG = Path(__file__).parents[4] / "agents"
TEAMS = TeamFile.model_validate(
    {
        "version": 1,
        "teams": {
            "eng-api-gateway": {"name": "A", "department": "E", "members": ["lena.rossi"]},
            "sales-na": {"name": "S", "department": "S", "members": ["ada.tanaka"]},
        },
    }
)


@pytest.mark.parametrize(
    ("requester", "member"),
    [
        ("lena.rossi", True),  # in the agent's team
        ("ada.tanaka", False),  # in another team
        ("admin", False),  # in no team
        (None, True),  # a scheduled run stands in for its team (M8)
    ],
)
def test_membership_of_the_runs_team(requester: str | None, member: bool) -> None:
    principal = Principal(requester, "triage", "eng-api-gateway")
    assert TeamDirectory(TEAMS).is_member(principal) is member


@pytest.mark.parametrize(
    "teams",
    [
        {
            "a": {"name": "A", "department": "D", "members": ["x"]},
            "b": {"name": "B", "department": "D", "members": ["x"]},
        },  # one person, two teams
        {"Not A Slug": {"name": "A", "department": "D", "members": []}},
        {"a": {"name": "A", "department": "D", "members": [], "lead": "x"}},  # unknown field
    ],
)
def test_a_bad_team_file_is_refused(tmp_path: Path, teams: dict) -> None:
    (tmp_path / "company").mkdir()
    (tmp_path / "company" / "teams.yaml").write_text(yaml.safe_dump({"version": 1, "teams": teams}))
    with pytest.raises(SpecError):
        load_teams(tmp_path)


def test_the_repos_team_file_loads() -> None:
    directory = team_directory(REPO_CONFIG)
    assert directory.team_of("olivia.marsh") == "eng-billing"  # the seed's (scripts/seed teams)
    assert directory.team_of("admin") is None
