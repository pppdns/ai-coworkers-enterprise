"""Spec schema v1: a typo or an unexpected value fails loudly (M2), and the repo's own specs load."""

from pathlib import Path

import pytest
import yaml

from foo_platform.management import SpecError, load_spec

REPO_CONFIG = Path(__file__).parents[4] / "config-repo"
GOOD = {
    "version": 1,
    "description": "d",
    "model": "default",
    "instructions": "Be useful.",
    "tools": ["redmine.search_issues"],
    "limits": {"steps": 5},
}


def _write(root: Path, body: object, team: str = "t", agent: str = "a") -> None:
    path = root / "teams" / team / "agents" / f"{agent}.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(yaml.safe_dump(body))


def test_a_spec_loads_with_its_team_agent_and_version(tmp_path: Path) -> None:
    _write(tmp_path, GOOD)
    loaded = load_spec(tmp_path, "t", "a")
    assert (loaded.team, loaded.agent, len(loaded.version)) == ("t", "a", 64)
    assert loaded.spec.limits.steps == 5


@pytest.mark.parametrize(
    "body",
    [
        GOOD | {"tool": ["redmine.search_issues"]},  # a typo of a field name
        GOOD | {"version": 2},
        GOOD | {"tools": ["search_issues"]},  # no server part
        GOOD | {"limits": {"steps": 0}},
        GOOD | {"limits": {"step": 5}},
        {k: v for k, v in GOOD.items() if k != "instructions"},
        "not a mapping",
    ],
)
def test_a_bad_spec_is_refused(tmp_path: Path, body: object) -> None:
    _write(tmp_path, body)
    with pytest.raises(SpecError):
        load_spec(tmp_path, "t", "a")


@pytest.mark.parametrize(("team", "agent"), [("t", "missing"), ("../t", "a"), ("t", "a/../b")])
def test_a_missing_or_unsafe_name_is_refused(tmp_path: Path, team: str, agent: str) -> None:
    _write(tmp_path, GOOD)
    with pytest.raises(SpecError):
        load_spec(tmp_path, team, agent)


def test_the_repos_own_specs_load() -> None:
    paths = sorted(REPO_CONFIG.glob("teams/*/agents/*.yaml"))
    assert paths
    for path in paths:
        load_spec(REPO_CONFIG, path.parents[1].name, path.stem)
