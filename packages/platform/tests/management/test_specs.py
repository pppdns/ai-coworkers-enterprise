"""Spec schema v1: a typo or an unexpected value fails loudly (M2), and the repo's own specs load."""

from pathlib import Path

import pytest
import yaml

from foo_platform.management import SpecError, list_specs, load_spec

REPO_CONFIG = Path(__file__).parents[4] / "config-repo"
GOOD = {
    "version": 1,
    "description": "d",
    "model": "default",
    "instructions": "Be useful.",
    "tools": ["redmine.search_issues"],
    "limits": {"steps": 5},
}


def _write(root: Path, body: object, team: str = "t", agent: str = "agent") -> None:
    path = root / "teams" / team / "agents" / f"{agent}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(body))


def test_a_spec_loads_with_its_team_agent_and_version(tmp_path: Path) -> None:
    _write(tmp_path, GOOD)
    loaded = load_spec(tmp_path, "t", "agent")
    assert (loaded.team, loaded.agent, len(loaded.version)) == ("t", "agent", 64)
    assert loaded.spec.limits.steps == 5


@pytest.mark.parametrize(
    "body",
    [
        GOOD | {"tool": ["redmine.search_issues"]},  # a typo of a field name
        GOOD | {"version": 2},
        GOOD | {"tools": ["search_issues"]},  # no server part
        GOOD | {"limits": {"steps": 0}},
        GOOD | {"limits": {"step": 5}},
        GOOD | {"bot": "9lives"},  # Mattermost usernames start with a letter
        GOOD | {"bot": "a-name-longer-than-22-chars"},
        {k: v for k, v in GOOD.items() if k != "instructions"},
        "not a mapping",
    ],
)
def test_a_bad_spec_is_refused(tmp_path: Path, body: object) -> None:
    _write(tmp_path, body)
    with pytest.raises(SpecError):
        load_spec(tmp_path, "t", "agent")


@pytest.mark.parametrize(
    ("team", "agent"), [("t", "missing"), ("../t", "agent"), ("t", "agent/../b")]
)
def test_a_missing_or_unsafe_name_is_refused(tmp_path: Path, team: str, agent: str) -> None:
    _write(tmp_path, GOOD)
    with pytest.raises(SpecError):
        load_spec(tmp_path, team, agent)


def test_the_bot_defaults_to_the_file_name_which_must_then_be_a_username(tmp_path: Path) -> None:
    _write(tmp_path, GOOD, agent="triage")
    _write(tmp_path, GOOD, agent="ab")  # too short for Mattermost
    assert load_spec(tmp_path, "t", "triage").bot == "triage"
    with pytest.raises(SpecError, match="set `bot:`"):
        load_spec(tmp_path, "t", "ab")


def test_two_agents_cannot_share_a_bot(tmp_path: Path) -> None:
    _write(tmp_path, GOOD | {"bot": "helper"}, team="t1", agent="one")
    _write(tmp_path, GOOD | {"bot": "helper"}, team="t2", agent="two")
    with pytest.raises(SpecError, match="claimed by t1/one and t2/two"):
        list_specs(tmp_path)


def test_the_repos_own_specs_load() -> None:
    assert list_specs(REPO_CONFIG)
