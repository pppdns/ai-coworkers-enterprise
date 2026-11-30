"""The default agents in agents/ (M41) against the real servers' tool lists and the real
policy files: every tool a spec names exists with a risk class, and what policy answers for it is what the agent is meant to do. A typo or a
lost grant fails here, not in a run."""

from pathlib import Path

import pytest
from coworkers_mcp_bookstack import RISKS as BOOKSTACK
from coworkers_mcp_gitea import RISKS as GITEA
from coworkers_mcp_mattermost import RISKS as MATTERMOST
from coworkers_mcp_redmine import RISKS as REDMINE

from coworkers_platform.management import SERVERS, list_specs, load_policies
from coworkers_platform.policy import decide

CONFIG = Path(__file__).parents[4] / "agents"
RISKS = {"redmine": REDMINE, "gitea": GITEA, "bookstack": BOOKSTACK, "mattermost": MATTERMOST}
SPECS = {f"{s.team}/{s.agent}": s for s in list_specs(CONFIG)}


def test_the_spec_loader_knows_every_server() -> None:
    assert set(RISKS) == SERVERS  # specs accept exactly the servers the gateway builds


@pytest.mark.parametrize("name", sorted(SPECS))
def test_every_tool_exists_and_policy_lets_a_member_use_it(name: str) -> None:
    loaded = SPECS[name]
    layers = load_policies(CONFIG, loaded.team)
    for tool in loaded.spec.tools:
        server, _, short = tool.partition(".")
        risk = RISKS[server].get(short)
        assert risk is not None, f"{name}: {tool} isn't a tool of {server}"
        expected = "ask" if risk in ("hard_write", "external") else "allow"
        assert decide(layers, loaded.spec.tools, tool, risk, member=True).effect == expected, tool


@pytest.mark.parametrize(
    ("name", "tool", "outsider"),
    [
        # Company-wide: anyone may file a ticket through it (M44); Redmine still decides where.
        ("it-helpdesk-na/helpdesk", "redmine.create_issue", "allow"),
        # A team's agent: someone outside the team reads, but doesn't write.
        ("eng-api-gateway/triage", "gitea.get_pull_request", "allow"),
        ("eng-api-gateway/triage", "gitea.request_review", "deny"),
        ("eng-api-gateway/triage", "gitea.merge_pr", "deny"),
        ("deal-desk-team/deal-desk", "redmine.create_issue", "allow"),
    ],
)
def test_what_someone_outside_the_owner_team_may_do(name: str, tool: str, outsider: str) -> None:
    loaded = SPECS[name]
    server, _, short = tool.partition(".")
    risk = RISKS[server][short]
    decision = decide(load_policies(CONFIG, loaded.team), loaded.spec.tools, tool, risk, False)
    assert decision.effect == outsider
