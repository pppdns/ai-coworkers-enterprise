"""Spec schema v1: a typo or an unexpected value fails loudly (M2), and the repo's own specs load."""

from pathlib import Path

import pytest
import yaml

from coworkers_platform.management import SpecError, list_specs, load_spec

REPO_CONFIG = Path(__file__).parents[4] / "agents"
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
        GOOD | {"tools": ["deepwiki.ask_wiki_question"]},  # not a built-in server (D29)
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


def _company(root: Path, body: object, agent: str = "helpdesk") -> None:
    path = root / "company" / "agents" / f"{agent}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(body))


def test_a_company_wide_agent_is_its_owner_teams_agent(tmp_path: Path) -> None:
    _company(tmp_path, GOOD | {"owner": "it"})
    loaded = load_spec(tmp_path, "it", "helpdesk")
    assert (loaded.team, loaded.company_wide) == ("it", True)
    assert [(s.team, s.agent) for s in list_specs(tmp_path)] == [("it", "helpdesk")]
    with pytest.raises(SpecError, match="no spec"):
        load_spec(tmp_path, "sales", "helpdesk")  # only its owner runs it


@pytest.mark.parametrize(
    ("team_spec", "company_spec", "error"),
    [
        (GOOD | {"owner": "t"}, None, "a team's agent doesn't"),
        (None, GOOD, "names its owner team"),
        (GOOD | {"bot": "helper"}, GOOD | {"owner": "x", "bot": "helper"}, "bot 'helper'"),
        (GOOD | {"bot": "one"}, GOOD | {"owner": "t", "bot": "two"}, "agent t/agent"),
    ],
)
def test_ownership_is_explicit_and_unique(
    tmp_path: Path, team_spec: dict | None, company_spec: dict | None, error: str
) -> None:
    if team_spec is not None:
        _write(tmp_path, team_spec)
    if company_spec is not None:
        _company(tmp_path, company_spec, agent="agent")
    with pytest.raises(SpecError, match=error):
        list_specs(tmp_path)
