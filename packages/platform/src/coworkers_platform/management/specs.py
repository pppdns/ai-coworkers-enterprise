"""Spec schema v2 (M2, D32): ``teams/<team>/agents/<name>.yaml``. The folder is the team and the
file name is the agent, so neither is repeated inside. Unknown fields are rejected.

``tools`` has a block per connector the agent supports (``redmine: [search_issues, ...]``), and
``needs`` the connector types it can't work without. A spec loads against the platform's
``Catalog``: a block naming no built-in connector is refused (D29); the blocks of disabled
connectors are dropped, and an agent a needed type has no enabled connector for is off, with the
reason. Resolved tools keep the ``<connector>.<tool>`` names policy and audit use (D31).

A company-wide agent (M44, MS4) is ``company/agents/<name>.yaml`` and names its ``owner`` team,
which a team's spec can't set. Everywhere else it is that team's agent: a run's team is the
owner (H4), and the owner's policy file is its team layer (M9). One team can't have a team
agent and a company-wide agent of the same name.

``bot`` (MS3, AQ10) is the name of the agent's own bot in chat (H3); it defaults to the file
name, must be unique across all specs, and must follow the enabled chat connector's rule for
names (R10)."""

from __future__ import annotations

import dataclasses
import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# A connector's name and its tools' names; a resolved tool is "<connector>.<tool>" (M9, M4).
_CONNECTOR = re.compile(r"^[a-z][a-z0-9_]*$")
_TOOL = re.compile(r"^[a-z0-9_]+$")
ConnectorType = Literal["chat", "git", "tickets", "docs"]  # D30; more as connectors need them


class SpecError(Exception):
    pass


# A chat connector's rule for bot names (R10): the pattern, and what it means, for messages.
type BotRule = tuple[re.Pattern[str], str]


@dataclass(frozen=True)
class Catalog:
    """The platform's connectors, which ``connectors`` owns: each one's type, which are on, and
    the enabled chat connector's rule for bot names, if one is on."""

    types: Mapping[str, ConnectorType]
    enabled: frozenset[str]
    bot_rule: BotRule | None = None


class Limits(BaseModel):
    """Optional; each can only lower the platform's default (M17)."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    steps: int | None = Field(default=None, gt=0)
    tokens: int | None = Field(default=None, gt=0)
    cost_usd: float | None = Field(default=None, gt=0)
    seconds: float | None = Field(default=None, gt=0)


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[2]
    description: str
    model: str = Field(min_length=1)  # an entry in the platform's model list, not a provider
    instructions: str = Field(min_length=1)
    needs: list[ConnectorType] = Field(default_factory=list)
    # connector → its tools; resolved, also the agent's policy layer (M9)
    tools: dict[str, list[str]] = Field(default_factory=dict)
    limits: Limits = Field(default_factory=Limits)
    bot: str | None = None  # the agent's bot's name in chat; the file name when unset
    owner: str | None = None  # a company-wide agent's owner team (M44); only there

    @field_validator("tools")
    @classmethod
    def _tool_names(cls, tools: dict[str, list[str]]) -> dict[str, list[str]]:
        for connector, names in tools.items():
            if not _CONNECTOR.match(connector):
                raise ValueError(f"bad connector name {connector!r}")
            if not names:
                raise ValueError(f"the {connector} block lists no tools")
            for name in names:
                if not _TOOL.match(name):
                    raise ValueError(f"tool {name!r} of {connector} isn't a tool name")
        return tools


@dataclass(frozen=True)
class LoadedSpec:
    team: str
    agent: str
    version: str  # the file's sha256 (M2)
    spec: Spec
    company_wide: bool = False  # from company/agents/, serving everyone (M44)
    tools: tuple[str, ...] = ()  # "<connector>.<tool>" of the enabled connectors' blocks
    off: str | None = None  # why the agent is off: a type it needs has no enabled connector

    @property
    def bot(self) -> str:
        return self.spec.bot or self.agent


def _resolve(where: Path, spec: Spec, catalog: Catalog) -> tuple[tuple[str, ...], str | None]:
    """The tools of the enabled connectors' blocks, and why the agent is off, if it is."""
    for connector in spec.tools:
        if connector not in catalog.types:
            raise SpecError(f"{where}: tools name {connector!r}, no built-in connector")
    supported = {kind: [c for c in spec.tools if catalog.types[c] == kind] for kind in spec.needs}
    for kind, names in supported.items():
        if not names:
            raise SpecError(f"{where}: needs a {kind} connector but has no tools for one")
    tools = tuple(
        f"{connector}.{tool}"
        for connector, names in spec.tools.items()
        if connector in catalog.enabled
        for tool in names
    )
    for kind, names in supported.items():
        if not any(c in catalog.enabled for c in names):
            return tools, f"needs a {kind} connector, and none of {', '.join(names)} is enabled"
    return tools, None


def _parse(config_dir: Path, path: Path) -> tuple[bytes, Spec]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise SpecError(f"no spec at {path.relative_to(config_dir)}") from None
    try:
        body = yaml.safe_load(raw)
        if isinstance(body, dict) and body.get("version") == 1:
            raise SpecError(
                f"{path.relative_to(config_dir)}: spec v1 isn't supported since R4; "
                "use version 2, with tools in a block per connector (agents/README.md)"
            )
        return raw, Spec.model_validate(body)
    except (yaml.YAMLError, ValidationError) as e:
        raise SpecError(f"{path.relative_to(config_dir)}: {e}") from e


def _checked(config_dir: Path, path: Path, loaded: LoadedSpec, catalog: Catalog) -> LoadedSpec:
    where = path.relative_to(config_dir)
    if loaded.company_wide != (loaded.spec.owner is not None):
        raise SpecError(
            f"{where}: a company-wide agent names its owner team; a team's agent doesn't"
        )
    if loaded.company_wide and not NAME.match(loaded.team):
        raise SpecError(f"{where}: bad owner team {loaded.team!r}")
    if catalog.bot_rule is not None:
        pattern, meaning = catalog.bot_rule
        if not pattern.match(loaded.bot):
            raise SpecError(f"{where}: bot name {loaded.bot!r} isn't {meaning}; set `bot:`")
    tools, off = _resolve(where, loaded.spec, catalog)
    return dataclasses.replace(loaded, tools=tools, off=off)


def load_spec(config_dir: Path, team: str, agent: str, catalog: Catalog) -> LoadedSpec:
    """The agent ``agent`` of ``team``: the team's own, or a company-wide one it owns, resolved
    against ``catalog``. An agent that's off loads too: callers check ``off``."""
    if not (NAME.match(team) and NAME.match(agent)):
        raise SpecError(f"bad team or agent name: {team!r}, {agent!r}")
    path = config_dir / "teams" / team / "agents" / f"{agent}.yaml"
    company = config_dir / "company" / "agents" / f"{agent}.yaml"
    if path.is_file():
        raw, spec = _parse(config_dir, path)
        return _checked(config_dir, path, LoadedSpec(team, agent, _sha(raw), spec), catalog)
    if company.is_file():
        raw, spec = _parse(config_dir, company)
        if spec.owner == team:
            loaded = LoadedSpec(team, agent, _sha(raw), spec, True)
            return _checked(config_dir, company, loaded, catalog)
    raise SpecError(f"no spec for agent {agent!r} of team {team!r}")


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def list_specs(config_dir: Path, catalog: Catalog) -> list[LoadedSpec]:
    """Every agent in ``agents/``: the teams' by team then name, then the company-wide
    ones. Fails on a bad spec, on two agents that claim the same bot, so neither gets the
    other's messages, and on a team agent and a company-wide one of the same team and name."""
    out: list[LoadedSpec] = []
    for path in sorted(config_dir.glob("teams/*/agents/*.yaml")):
        out.append(load_spec(config_dir, path.parents[1].name, path.stem, catalog))
    for path in sorted(config_dir.glob("company/agents/*.yaml")):
        if not NAME.match(path.stem):
            raise SpecError(f"bad agent name: {path.stem!r}")
        raw, spec = _parse(config_dir, path)
        loaded = LoadedSpec(spec.owner or "", path.stem, _sha(raw), spec, True)
        out.append(_checked(config_dir, path, loaded, catalog))
    seen: dict[str, LoadedSpec] = {}
    for loaded in out:
        for key, what in (
            (f"bot:{loaded.bot}", f"bot {loaded.bot!r}"),
            (f"agent:{loaded.team}/{loaded.agent}", f"agent {loaded.team}/{loaded.agent}"),
        ):
            if (other := seen.get(key)) is not None:
                where = "a company-wide agent" if loaded.company_wide else "a team's agent"
                raise SpecError(
                    f"{what} is claimed by {other.team}/{other.agent} and "
                    f"{loaded.team}/{loaded.agent} ({where})"
                )
            seen[key] = loaded
    return out
