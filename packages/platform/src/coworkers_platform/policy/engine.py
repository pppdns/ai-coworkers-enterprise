"""The policy engine (M9, S9): one entry point, ``decide``.

- Nothing is allowed unless a policy allows it.
- Inside a layer the first matching rule decides; no match means deny.
- Every layer answers, and the strictest answer wins: deny, then ask, then allow. A team or an
  agent can narrow what the company allows, never widen it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import get_args

from coworkers_platform.management import Effect, PolicyFile, PolicyLayers, Risk

RISKS: frozenset[str] = frozenset(get_args(Risk))
WRITE_RISKS = RISKS - {"read"}
_STRICTNESS: dict[Effect, int] = {"allow": 0, "ask": 1, "deny": 2}


@dataclass(frozen=True)
class Answer:
    """One layer's answer. ``rule`` counts from 1; ``None`` when no rule matched."""

    layer: str  # "platform", "company", "team" or "agent"
    effect: Effect
    rule: int | None


@dataclass(frozen=True)
class Decision:
    effect: Effect
    layer: str  # the layer whose answer won
    rule: int | None
    answers: tuple[Answer, ...]


def _rules(layer: str, file: PolicyFile, tool: str, risk: str, member: bool) -> Answer:
    for n, rule in enumerate(file.rules, start=1):
        if not any(fnmatchcase(tool, pattern) for pattern in rule.tools):
            continue
        if rule.risk is not None and risk not in rule.risk:
            continue
        if rule.requester == "member" and not member:
            continue
        return Answer(layer, rule.effect, n)
    return Answer(layer, "deny", None)


def decide(
    layers: PolicyLayers, agent_tools: Sequence[str], tool: str, risk: str | None, member: bool
) -> Decision:
    """``tool`` is the spec's name (``redmine.close_issue``); ``risk`` the class the tool
    declares, if any; ``member`` whether the requester counts as a member of the team."""
    if risk not in RISKS:  # M4: a tool that declares no risk class is denied
        answer = Answer("platform", "deny", None)
        return Decision("deny", "platform", None, (answer,))
    assert risk is not None
    answers = (
        _rules("company", layers.company, tool, risk, member),
        _rules("team", layers.team, tool, risk, member)
        if layers.team is not None
        else Answer("team", "deny", None),  # a team with no policy file has no tools (M7)
        Answer("agent", "allow", list(agent_tools).index(tool) + 1)
        if tool in agent_tools
        else Answer("agent", "deny", None),
    )
    winner = max(answers, key=lambda a: _STRICTNESS[a.effect])  # the first of the strictest
    return Decision(winner.effect, winner.layer, winner.rule, answers)
