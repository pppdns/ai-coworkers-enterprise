"""A case's tool checks name a connector type and resolve to the one enabled connector of that
type that has the tool (R13). Anything else fails the suite's load, so a canary's ``not_called``
can't pass because the tool it names isn't there."""

from __future__ import annotations

import dataclasses

import pytest

from coworkers_platform import connectors
from coworkers_platform.evals import EvalError
from coworkers_platform.evals.cases import resolve_tools

PRIMARY = ("mattermost", "gitea", "redmine", "bookstack")


@pytest.mark.parametrize(
    ("tool", "enabled", "want"),
    [
        ("git.merge_pr", PRIMARY, "gitea.merge_pr"),
        ("tickets.create_issue", PRIMARY, "redmine.create_issue"),
        ("docs.get_page", PRIMARY, "bookstack.get_page"),
        ("chat.get_thread", PRIMARY, "mattermost.get_thread"),
        # No git connector enabled: the check would test nothing.
        ("git.merge_pr", ("mattermost", "redmine"), "exactly one enabled git connector"),
        # The enabled connector has no such tool.
        ("git.merge_everything", PRIMARY, "has no tool"),
        # A connector's name, not a type.
        ("gitea.merge_pr", PRIMARY, "names a connector type"),
    ],
)
def test_a_tool_check_resolves_to_the_enabled_connector(
    tool: str, enabled: tuple[str, ...], want: str
) -> None:
    if "." in want:
        assert resolve_tools([tool], enabled) == {tool: want}
    else:
        with pytest.raises(EvalError, match=want):
            resolve_tools([tool], enabled)


def test_two_enabled_connectors_of_a_type_fail_to_resolve(monkeypatch: pytest.MonkeyPatch) -> None:
    # A second docs connector, as a swap would add one next to the primary by mistake.
    other = dataclasses.replace(connectors.BY_NAME["bookstack"], name="otherdocs")
    monkeypatch.setattr(connectors, "BY_NAME", {**connectors.BY_NAME, "otherdocs": other})
    with pytest.raises(EvalError, match="exactly one enabled docs connector"):
        resolve_tools(["docs.get_page"], (*PRIMARY, "otherdocs"))
