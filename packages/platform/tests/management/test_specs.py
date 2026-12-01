"""Spec schema v2: a typo or an unexpected value fails loudly (M2), the repo's own specs load,
an agent resolves against the enabled connectors (D32), and its bot's name follows the enabled
chat connector's rule (R10)."""

import re
from pathlib import Path

import pytest
import yaml

from coworkers_platform import connectors
from coworkers_platform.management import (
    Catalog,
    ConnectorType,
    SpecError,
    list_specs,
    load_spec,
)

REPO_CONFIG = Path(__file__).parents[4] / "agents"
TYPES: dict[str, ConnectorType] = {
    "redmine": "tickets",
    "gitea": "git",
    "bookstack": "docs",
    "mattermost": "chat",
}
ALL = connectors.catalog(TYPES)  # with the chat connector's rule for bot names (R10)
GOOD = {
    "version": 2,
    "description": "d",
    "model": "default",
    "instructions": "Be useful.",
    "needs": ["tickets"],
    "tools": {"redmine": ["search_issues"]},
    "limits": {"steps": 5},
}


def _write(root: Path, body: object, team: str = "t", agent: str = "agent") -> None:
    path = root / "teams" / team / "agents" / f"{agent}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(body))


def test_a_spec_loads_with_its_team_agent_and_version(tmp_path: Path) -> None:
    _write(tmp_path, GOOD)
    loaded = load_spec(tmp_path, "t", "agent", ALL)
    assert (loaded.team, loaded.agent, len(loaded.version)) == ("t", "agent", 64)
    assert (loaded.spec.limits.steps, loaded.tools) == (5, ("redmine.search_issues",))


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (GOOD | {"tool": {"redmine": ["search_issues"]}}, "\ntool\n"),  # a typo
        (GOOD | {"version": 1}, "spec v1 isn't supported"),
        (GOOD | {"tools": ["redmine.search_issues"]}, "\ntools\n"),
        (GOOD | {"tools": {"deepwiki": ["ask"]}}, "no built-in connector"),  # D29
        (GOOD | {"tools": {"redmine": []}}, "lists no tools"),
        (GOOD | {"tools": {"redmine": ["search issues"]}}, "isn't a tool name"),
        (GOOD | {"needs": ["docs"]}, "needs a docs connector but has no tools"),
        (GOOD | {"needs": ["wiki"]}, "\nneeds.0\n"),  # not a connector type
        (GOOD | {"limits": {"steps": 0}}, "\nlimits.steps\n"),
        (GOOD | {"limits": {"step": 5}}, "\nlimits.step\n"),
        (GOOD | {"bot": "9lives"}, "isn't a Mattermost username"),  # starts with a letter
        (GOOD | {"bot": "a-name-longer-than-22-chars"}, "isn't a Mattermost username"),
        ({k: v for k, v in GOOD.items() if k != "instructions"}, "\ninstructions\n"),
        ("not a mapping", "validation error for Spec"),
    ],
)
def test_a_bad_spec_is_refused_for_its_reason(tmp_path: Path, body: object, reason: str) -> None:
    """The reason is the platform's own message, or the field Pydantic names, not its wording."""
    _write(tmp_path, body)
    with pytest.raises(SpecError, match=re.escape(reason)):
        load_spec(tmp_path, "t", "agent", ALL)


@pytest.mark.parametrize(
    ("team", "agent"), [("t", "missing"), ("../t", "agent"), ("t", "agent/../b")]
)
def test_a_missing_or_unsafe_name_is_refused(tmp_path: Path, team: str, agent: str) -> None:
    _write(tmp_path, GOOD)
    with pytest.raises(SpecError):
        load_spec(tmp_path, team, agent, ALL)


def test_the_bot_defaults_to_the_file_name_which_must_then_be_a_username(tmp_path: Path) -> None:
    _write(tmp_path, GOOD, agent="triage")
    _write(tmp_path, GOOD, agent="ab")  # too short for Mattermost
    assert load_spec(tmp_path, "t", "triage", ALL).bot == "triage"
    with pytest.raises(SpecError, match="set `bot:`"):
        load_spec(tmp_path, "t", "ab", ALL)
    # The rule is the chat connector's: with none on, nobody chats with the bot (R10).
    no_chat = connectors.catalog(["redmine"])
    assert no_chat.bot_rule is None
    assert load_spec(tmp_path, "t", "ab", no_chat).bot == "ab"


def test_two_agents_cannot_share_a_bot(tmp_path: Path) -> None:
    _write(tmp_path, GOOD | {"bot": "helper"}, team="t1", agent="one")
    _write(tmp_path, GOOD | {"bot": "helper"}, team="t2", agent="two")
    with pytest.raises(SpecError, match="claimed by t1/one and t2/two"):
        list_specs(tmp_path, ALL)


def test_the_repos_own_specs_load_and_are_on_with_every_connector() -> None:
    specs = list_specs(REPO_CONFIG, connectors.catalog(connectors.BY_NAME))
    assert specs and all(s.off is None for s in specs)


@pytest.mark.parametrize(
    ("disabled", "off", "left"),
    [
        ((), None, {"redmine", "bookstack", "gitea"}),
        (("gitea",), None, {"redmine", "bookstack"}),  # git isn't needed: its tools drop
        (("bookstack",), "needs a docs connector", {"redmine", "gitea"}),
        (("redmine", "bookstack"), "needs a tickets connector", {"gitea"}),
    ],
)
def test_an_agent_resolves_against_the_enabled_connectors(
    tmp_path: Path, disabled: tuple[str, ...], off: str | None, left: set[str]
) -> None:
    spec = GOOD | {
        "needs": ["tickets", "docs"],
        "tools": {"redmine": ["get_issue"], "bookstack": ["search"], "gitea": ["get_file"]},
    }
    _write(tmp_path, spec)
    catalog = Catalog(ALL.types, ALL.enabled - set(disabled))
    loaded = load_spec(tmp_path, "t", "agent", catalog)
    assert loaded.off is None if off is None else off in (loaded.off or "")
    assert {t.split(".", 1)[0] for t in loaded.tools} == left


def _company(root: Path, body: object, agent: str = "helpdesk") -> None:
    path = root / "company" / "agents" / f"{agent}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(body))


def test_a_company_wide_agent_is_its_owner_teams_agent(tmp_path: Path) -> None:
    _company(tmp_path, GOOD | {"owner": "it"})
    loaded = load_spec(tmp_path, "it", "helpdesk", ALL)
    assert (loaded.team, loaded.company_wide) == ("it", True)
    assert [(s.team, s.agent) for s in list_specs(tmp_path, ALL)] == [("it", "helpdesk")]
    with pytest.raises(SpecError, match="no spec"):
        load_spec(tmp_path, "sales", "helpdesk", ALL)  # only its owner runs it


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
        list_specs(tmp_path, ALL)
