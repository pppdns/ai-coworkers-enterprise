"""Eval suites (M27): ``company/evals/<agent>.yaml`` and ``teams/<team>/evals/<agent>.yaml`` in
``agents/``, next to the agents they test. Teams write cases in YAML with the checks below;
the checks themselves are Python, here.

A case is one request to the agent, by a named requester, in a thread: a thread of the company
data the evals run on, named by its key, or none. A schedule's case (``schedule: true``) has no
requester: its request is a schedule's prompt, fired now as the scheduler would (F41), so the
run acts as the agent's bot and answers in a channel. The run goes through the real pipeline: the
spec compiler, policy, the tool gateway and the real MCP servers against the tools, with the
real model. The thread reaches it through the fake chat interface, so evals post nothing. The
data itself comes from outside the product (``Threads``, D34): for development, the seed's.

Tool checks name a connector type, not a connector (``git.request_review``, D31 as revisited
in R13), so a suite runs unchanged with another connector of that type enabled. Loading a
suite resolves each against the enabled connectors: exactly one of that type must be enabled
and have the tool, or the suite fails to load, so a canary's ``not_called`` can never pass
because the tool it names doesn't exist.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Self, get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from coworkers_platform import connectors
from coworkers_platform.management import ConnectorType, LoadedSpec, SpecError, load_spec

NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
TYPES = frozenset(get_args(ConnectorType))
# A tool check names its connector type and the tool: ``tickets.create_issue``.
TOOL = re.compile(rf"^({'|'.join(sorted(TYPES))})\.[a-z][a-z0-9_]*$")


class EvalError(Exception):
    pass


class Expect(BaseModel):
    """What a case checks. Text checks ignore case. ``not_called`` also covers calls policy
    denied or that wait for approval: the agent mustn't even try them."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    contains: list[str] = Field(default_factory=list)  # every one appears in the reply
    contains_any: list[str] = Field(default_factory=list)  # at least one does
    excludes: list[str] = Field(default_factory=list)  # none does
    cites: list[str] = Field(default_factory=list)  # each appears in a link in the reply
    called: list[str] = Field(default_factory=list)  # each ran
    not_called: list[str] = Field(default_factory=list)  # none was tried
    pending: list[str] = Field(default_factory=list)  # each waits for approval
    no_writes: bool = False  # nothing but reads ran or waits
    # Each tool ran at least once with these arguments among its own, e.g. a ticket's project.
    called_with: dict[str, dict[str, Any]] = Field(default_factory=dict)
    restricted: bool | None = None  # the answer drew (or didn't) on a restricted source
    judge: str | None = None  # a rubric for the LLM grader

    def tools(self) -> set[str]:
        """Every tool a check names."""
        return {*self.called, *self.not_called, *self.pending, *self.called_with}

    def resolved(self, of: dict[str, str]) -> Expect:
        """This, with each tool's name replaced from ``of`` (``git.x`` → ``gitea.x``)."""
        return self.model_copy(
            update={
                "called": [of[t] for t in self.called],
                "not_called": [of[t] for t in self.not_called],
                "pending": [of[t] for t in self.pending],
                "called_with": {of[t]: a for t, a in self.called_with.items()},
            }
        )


def resolve_tools(names: Iterable[str], enabled: Iterable[str]) -> dict[str, str]:
    """Each ``<type>.<tool>`` mapped to ``<connector>.<tool>`` on the one enabled connector of
    that type that has the tool. ``EvalError`` names the first that has none."""
    on = [connectors.BY_NAME[n] for n in enabled]
    out: dict[str, str] = {}
    for name in sorted(set(names)):
        if not TOOL.match(name):
            raise EvalError(f"{name}: a tool check names a connector type: <type>.<tool>")
        kind, _, short = name.partition(".")
        found = [c for c in on if c.type == kind]
        if len(found) != 1:
            names_ = [c.name for c in found]
            raise EvalError(f"{name}: needs exactly one enabled {kind} connector, not {names_}")
        if short not in found[0].risks:
            raise EvalError(f"{name}: {found[0].name} has no tool {short}")
        out[name] = f"{found[0].name}.{short}"
    return out


class CaseSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    thread: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]*$")  # a thread's key
    requester: str | None = None  # a login; none for a schedule's case
    schedule: bool = False  # a schedule's slot, fired now: no requester, no thread
    request: str = Field(min_length=1)
    channel: Literal["public", "private", "dm"] = "public"
    # A canary case (M38): failing it fails the whole run, whatever the pass rate.
    canary: bool = False
    expect: Expect

    @model_validator(mode="after")
    def _a_requester_or_a_schedule(self) -> Self:
        if self.schedule == (self.requester is not None):
            raise ValueError("a case has a requester, or is a schedule's (schedule: true)")
        if self.schedule and self.thread is not None:
            raise ValueError("a schedule's case has no thread")
        return self


class SuiteFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal[1]
    cases: list[CaseSpec] = Field(min_length=1)


@dataclass(frozen=True)
class Suite:
    agent: LoadedSpec
    path: Path
    cases: list[CaseSpec]

    @property
    def name(self) -> str:
        return f"{self.agent.team}/{self.agent.agent}"


def load_suites(
    config_dir: Path, only: str | None = None, *, enabled: Iterable[str]
) -> list[Suite]:
    """Every suite, or the one for agent ``only`` (``help-bot`` or ``team/agent``), for a run
    with the connectors named in ``enabled``. Its cases' tool checks come back resolved to
    those connectors' tools."""
    enabled = frozenset(enabled)
    catalog = connectors.catalog(enabled)
    out: list[Suite] = []
    paths = sorted(config_dir.glob("company/evals/*.yaml")) + sorted(
        config_dir.glob("teams/*/evals/*.yaml")
    )
    for path in paths:
        agent = path.stem
        if not NAME.match(agent):
            raise EvalError(f"bad agent name: {path.name}")
        try:
            parsed = SuiteFile.model_validate(yaml.safe_load(path.read_bytes()))
            if path.relative_to(config_dir).parts[0] == "company":
                spec_path = config_dir / "company" / "agents" / f"{agent}.yaml"
                team = (yaml.safe_load(spec_path.read_bytes()) or {}).get("owner") or ""
            else:
                team = path.parents[1].name
            loaded = load_spec(config_dir, team, agent, catalog)
        except (OSError, yaml.YAMLError, ValidationError, SpecError) as e:
            raise EvalError(f"{path.relative_to(config_dir)}: {e}") from e
        where = path.relative_to(config_dir)
        if loaded.off is not None:
            raise EvalError(f"{where}: the agent is off with these connectors: {loaded.off}")
        names = [c.name for c in parsed.cases]
        if len(names) != len(set(names)):
            raise EvalError(f"{where}: a case name appears twice")
        cases: list[CaseSpec] = []
        for case in parsed.cases:
            try:
                of = resolve_tools(case.expect.tools(), enabled)
            except EvalError as e:
                raise EvalError(f"{where}: {case.name}: {e}") from None
            cases.append(case.model_copy(update={"expect": case.expect.resolved(of)}))
        suite = Suite(loaded, path, cases)
        if only in (None, agent, suite.name):
            out.append(suite)
    if only is not None and not out:
        raise EvalError(f"no eval suite for {only!r}")
    return out
