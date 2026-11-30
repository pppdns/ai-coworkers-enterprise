"""Policy table tests (M9, M10): default deny, first match inside a layer, strictest across
layers, and the example in docs/ARCHITECTURE.md."""

from pathlib import Path

import pytest
import yaml

from coworkers_platform.management import PolicyFile, PolicyLayers, SpecError, load_policies
from coworkers_platform.policy import decide

REPO_CONFIG = Path(__file__).parents[4] / "agents"


def _file(*rules: dict) -> PolicyFile:
    return PolicyFile.model_validate({"version": 1, "rules": list(rules)})


# The example in docs/ARCHITECTURE.md#identity-permissions-and-policy.
COMPANY = _file(
    {"tools": ["*"], "risk": ["read", "write"], "effect": "allow"},
    {"tools": ["*"], "risk": ["hard_write", "external"], "effect": "ask"},
)
TEAM = _file(
    {"tools": ["redmine.*"], "requester": "member", "effect": "allow"},
    {"tools": ["redmine.search_issues", "redmine.get_issue"], "effect": "allow"},
)
EXAMPLE = PolicyLayers(COMPANY, TEAM)
AGENT = ["redmine.search_issues", "redmine.create_issue", "redmine.close_issue"]


@pytest.mark.parametrize(
    ("layers", "tool", "risk", "member", "effect", "layer"),
    [
        # A member's hard write: company asks, team and agent allow; the strictest wins.
        (EXAMPLE, "redmine.close_issue", "hard_write", True, "ask", "company"),
        # Someone outside the team: no team rule matches their close, so deny.
        (EXAMPLE, "redmine.close_issue", "hard_write", False, "deny", "team"),
        # ...but the team lets anyone read.
        (EXAMPLE, "redmine.search_issues", "read", False, "allow", "company"),
        (EXAMPLE, "redmine.create_issue", "write", True, "allow", "company"),
        (EXAMPLE, "redmine.create_issue", "write", False, "deny", "team"),
        # Not in the agent's tools list: denied whatever the others say.
        (EXAMPLE, "redmine.get_issue", "read", True, "deny", "agent"),
        # A tool that declares no risk class, or an unknown one, is denied (M4).
        (EXAMPLE, "redmine.search_issues", None, True, "deny", "platform"),
        (EXAMPLE, "redmine.search_issues", "admin", True, "deny", "platform"),
        # A team with no policy file has no tools (M7).
        (PolicyLayers(COMPANY, None), "redmine.search_issues", "read", True, "deny", "team"),
        # No matching rule in the company layer means deny.
        (PolicyLayers(_file(), TEAM), "redmine.search_issues", "read", True, "deny", "company"),
        # First match inside a layer: a specific rule above a general one loosens it.
        (
            PolicyLayers(
                _file(
                    {"tools": ["redmine.close_issue"], "effect": "allow"},
                    {"tools": ["*"], "risk": ["hard_write"], "effect": "ask"},
                ),
                TEAM,
            ),
            "redmine.close_issue",
            "hard_write",
            True,
            "allow",
            "company",
        ),
        # ...and tightens one: a team can deny what the company allows.
        (
            PolicyLayers(
                COMPANY,
                _file(
                    {"tools": ["redmine.create_issue"], "effect": "deny"},
                    {"tools": ["redmine.*"], "effect": "allow"},
                ),
            ),
            "redmine.create_issue",
            "write",
            True,
            "deny",
            "team",
        ),
        # A team allow can't widen a company ask.
        (
            PolicyLayers(COMPANY, _file({"tools": ["*"], "effect": "allow"})),
            "redmine.close_issue",
            "hard_write",
            False,
            "ask",
            "company",
        ),
        # "anyone" matches people outside the team too.
        (
            PolicyLayers(
                COMPANY, _file({"tools": ["redmine.*"], "requester": "anyone", "effect": "allow"})
            ),
            "redmine.create_issue",
            "write",
            False,
            "allow",
            "company",
        ),
    ],
)
def test_decide(
    layers: PolicyLayers, tool: str, risk: str | None, member: bool, effect: str, layer: str
) -> None:
    decision = decide(layers, AGENT, tool, risk, member)
    assert (decision.effect, decision.layer) == (effect, layer)


def test_every_layer_answer_is_kept_for_the_audit_entry() -> None:
    decision = decide(EXAMPLE, AGENT, "redmine.close_issue", "hard_write", True)
    assert [(a.layer, a.effect, a.rule) for a in decision.answers] == [
        ("company", "ask", 2),
        ("team", "allow", 1),
        ("agent", "allow", 3),
    ]


@pytest.mark.parametrize(
    "body",
    [
        {"version": 1, "rules": [{"tools": ["*"], "effect": "permit"}]},
        {"version": 1, "rules": [{"tools": ["*"], "risk": ["delete"], "effect": "allow"}]},
        {"version": 1, "rules": [{"tools": ["*"], "requester": "lead", "effect": "allow"}]},
        {"version": 1, "rules": [{"tool": ["*"], "effect": "allow"}]},  # a typo
        {"version": 1, "rules": [{"tools": [], "effect": "allow"}]},
        {"version": 2, "rules": []},
    ],
)
def test_a_bad_policy_file_is_refused(tmp_path: Path, body: dict) -> None:
    (tmp_path / "company").mkdir()
    (tmp_path / "company" / "policy.yaml").write_text(yaml.safe_dump(body))
    with pytest.raises(SpecError):
        load_policies(tmp_path, "t")


def test_the_repos_policy_files_load() -> None:
    for team in sorted(p.name for p in (REPO_CONFIG / "teams").iterdir()):
        load_policies(REPO_CONFIG, team)
