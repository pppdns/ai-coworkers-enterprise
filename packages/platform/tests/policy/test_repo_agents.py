"""The default agents in agents/ (M41) against the real servers' tool lists, the teams'
remote MCP server files (M45) and the real policy files: every tool a spec names exists with
a risk class, and what policy answers for it is what the agent is meant to do. A typo or a
lost grant fails here, not in a run."""

from pathlib import Path

import pytest
from coworkers_mcp_bookstack import RISKS as BOOKSTACK
from coworkers_mcp_gitea import RISKS as GITEA
from coworkers_mcp_mattermost import RISKS as MATTERMOST
from coworkers_mcp_redmine import RISKS as REDMINE

from coworkers_platform.management import (
    PLATFORM_SERVERS,
    list_specs,
    load_policies,
    load_remote_servers,
)
from coworkers_platform.policy import decide

CONFIG = Path(__file__).parents[4] / "agents"
RISKS = {"redmine": REDMINE, "gitea": GITEA, "bookstack": BOOKSTACK, "mattermost": MATTERMOST}
SPECS = {f"{s.team}/{s.agent}": s for s in list_specs(CONFIG)}


def test_the_platform_s_server_names_are_reserved() -> None:
    assert set(RISKS) == PLATFORM_SERVERS  # a team's remote server can't shadow one


@pytest.mark.parametrize("name", sorted(SPECS))
def test_every_tool_exists_and_policy_lets_a_member_use_it(name: str) -> None:
    loaded = SPECS[name]
    layers = load_policies(CONFIG, loaded.team)
    servers = {tool.split(".", 1)[0] for tool in loaded.spec.tools}
    remote = load_remote_servers(CONFIG, loaded.team, servers)
    for tool in loaded.spec.tools:
        server, _, short = tool.partition(".")
        if server in remote:
            risk = remote[server].risk(short) if short in remote[server].tools else None
        else:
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
        # A remote server outside Foo (M45): the team keeps it to its own people.
        ("eng-architecture/research", "deepwiki.ask_wiki_question", "deny"),
        ("eng-architecture/research", "gitea.get_file", "allow"),
    ],
)
def test_what_someone_outside_the_owner_team_may_do(name: str, tool: str, outsider: str) -> None:
    loaded = SPECS[name]
    server, _, short = tool.partition(".")
    remote = load_remote_servers(CONFIG, loaded.team, [server])
    risk = remote[server].risk(short) if server in remote else RISKS[server][short]
    decision = decide(load_policies(CONFIG, loaded.team), loaded.spec.tools, tool, risk, False)
    assert decision.effect == outsider
