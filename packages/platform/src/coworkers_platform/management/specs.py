"""Spec schema v1 (M2): ``teams/<team>/agents/<name>.yaml``. The folder is the team and the
file name is the agent, so neither is repeated inside. Unknown fields are rejected.

A company-wide agent (M44, MS4) is ``company/agents/<name>.yaml`` and names its ``owner`` team,
which a team's spec can't set. Everywhere else it is that team's agent: a run's team is the
owner (H4), and the owner's policy file is its team layer (M9). One team can't have a team
agent and a company-wide agent of the same name.

``bot`` (MS3, AQ10) is the username of the agent's own Mattermost bot (H3); it defaults to the
file name, and must be a valid Mattermost username, unique across all specs."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# "<server>.<tool>", the name the policy layer and the tool gateway use (M9, M4).
_TOOL = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
# The built-in MCP servers a spec's tools may name (D29). R4 replaces this list with the
# connector registry.
SERVERS: frozenset[str] = frozenset({"redmine", "gitea", "bookstack", "mattermost"})
# Mattermost's rule for usernames, bots included: a letter, then 2 to 21 of [a-z0-9._-].
BOT = re.compile(r"^[a-z][a-z0-9._-]{2,21}$")


class SpecError(Exception):
    pass


class Limits(BaseModel):
    """Optional; each can only lower the platform's default (M17)."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    steps: int | None = Field(default=None, gt=0)
    tokens: int | None = Field(default=None, gt=0)
    cost_usd: float | None = Field(default=None, gt=0)
    seconds: float | None = Field(default=None, gt=0)


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1]
    description: str
    model: str = Field(min_length=1)  # an entry in the platform's model list, not a provider
    instructions: str = Field(min_length=1)
    tools: list[str] = Field(default_factory=list)  # also the agent's policy layer (M9)
    limits: Limits = Field(default_factory=Limits)
    bot: str | None = None  # the Mattermost bot's username; the file name when unset
    owner: str | None = None  # a company-wide agent's owner team (M44); only there

    @field_validator("tools")
    @classmethod
    def _tool_names(cls, tools: list[str]) -> list[str]:
        for tool in tools:
            if not _TOOL.match(tool):
                raise ValueError(f"tool {tool!r} isn't <server>.<tool>")
            if tool.split(".", 1)[0] not in SERVERS:
                raise ValueError(f"tool {tool!r} names no built-in MCP server")
        return tools


@dataclass(frozen=True)
class LoadedSpec:
    team: str
    agent: str
    version: str  # the file's sha256 (M2)
    spec: Spec
    company_wide: bool = False  # from company/agents/, serving everyone (M44)

    @property
    def bot(self) -> str:
        return self.spec.bot or self.agent


def _parse(config_dir: Path, path: Path) -> tuple[bytes, Spec]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise SpecError(f"no spec at {path.relative_to(config_dir)}") from None
    try:
        return raw, Spec.model_validate(yaml.safe_load(raw))
    except (yaml.YAMLError, ValidationError) as e:
        raise SpecError(f"{path.relative_to(config_dir)}: {e}") from e


def _checked(config_dir: Path, path: Path, loaded: LoadedSpec) -> LoadedSpec:
    where = path.relative_to(config_dir)
    if loaded.company_wide != (loaded.spec.owner is not None):
        raise SpecError(
            f"{where}: a company-wide agent names its owner team; a team's agent doesn't"
        )
    if loaded.company_wide and not NAME.match(loaded.team):
        raise SpecError(f"{where}: bad owner team {loaded.team!r}")
    if not BOT.match(loaded.bot):
        raise SpecError(
            f"{where}: bot username {loaded.bot!r} isn't a Mattermost username (a letter, "
            "then 2 to 21 of a-z, 0-9, '.', '_', '-'); set `bot:`"
        )
    return loaded


def load_spec(config_dir: Path, team: str, agent: str) -> LoadedSpec:
    """The agent ``agent`` of ``team``: the team's own, or a company-wide one it owns."""
    if not (NAME.match(team) and NAME.match(agent)):
        raise SpecError(f"bad team or agent name: {team!r}, {agent!r}")
    path = config_dir / "teams" / team / "agents" / f"{agent}.yaml"
    company = config_dir / "company" / "agents" / f"{agent}.yaml"
    if path.is_file():
        raw, spec = _parse(config_dir, path)
        return _checked(config_dir, path, LoadedSpec(team, agent, _sha(raw), spec))
    if company.is_file():
        raw, spec = _parse(config_dir, company)
        if spec.owner == team:
            return _checked(config_dir, company, LoadedSpec(team, agent, _sha(raw), spec, True))
    raise SpecError(f"no spec for agent {agent!r} of team {team!r}")


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def list_specs(config_dir: Path) -> list[LoadedSpec]:
    """Every agent in ``agents/``: the teams' by team then name, then the company-wide
    ones. Fails on a bad spec, on two agents that claim the same bot, so neither gets the
    other's messages, and on a team agent and a company-wide one of the same team and name."""
    out: list[LoadedSpec] = []
    for path in sorted(config_dir.glob("teams/*/agents/*.yaml")):
        out.append(load_spec(config_dir, path.parents[1].name, path.stem))
    for path in sorted(config_dir.glob("company/agents/*.yaml")):
        if not NAME.match(path.stem):
            raise SpecError(f"bad agent name: {path.stem!r}")
        raw, spec = _parse(config_dir, path)
        out.append(
            _checked(
                config_dir, path, LoadedSpec(spec.owner or "", path.stem, _sha(raw), spec, True)
            )
        )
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
