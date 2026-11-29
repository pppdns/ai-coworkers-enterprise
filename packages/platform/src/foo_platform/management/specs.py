"""Spec schema v1 (M2): ``teams/<team>/agents/<name>.yaml``. The folder is the team and the
file name is the agent, so neither is repeated inside. Unknown fields are rejected.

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
_TOOL = re.compile(r"^[a-z0-9_-]+\.[a-z0-9_]+$")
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

    @field_validator("tools")
    @classmethod
    def _tool_names(cls, tools: list[str]) -> list[str]:
        for tool in tools:
            if not _TOOL.match(tool):
                raise ValueError(f"tool {tool!r} isn't <server>.<tool>")
        return tools


@dataclass(frozen=True)
class LoadedSpec:
    team: str
    agent: str
    version: str  # the file's sha256 until the config repo exists; from MS5 the commit (M2)
    spec: Spec

    @property
    def bot(self) -> str:
        return self.spec.bot or self.agent


def load_spec(config_dir: Path, team: str, agent: str) -> LoadedSpec:
    if not (NAME.match(team) and NAME.match(agent)):
        raise SpecError(f"bad team or agent name: {team!r}, {agent!r}")
    path = config_dir / "teams" / team / "agents" / f"{agent}.yaml"
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise SpecError(f"no spec for agent {agent!r} of team {team!r}") from None
    try:
        spec = Spec.model_validate(yaml.safe_load(raw))
    except (yaml.YAMLError, ValidationError) as e:
        raise SpecError(f"{path.relative_to(config_dir)}: {e}") from e
    loaded = LoadedSpec(team, agent, hashlib.sha256(raw).hexdigest(), spec)
    if not BOT.match(loaded.bot):
        raise SpecError(
            f"{path.relative_to(config_dir)}: bot username {loaded.bot!r} isn't a Mattermost "
            "username (a letter, then 2 to 21 of a-z, 0-9, '.', '_', '-'); set `bot:`"
        )
    return loaded


def list_specs(config_dir: Path) -> list[LoadedSpec]:
    """Every agent in the config repo, by team then name. Fails on a bad spec or on two
    agents that claim the same bot, so neither gets the other's messages."""
    out: list[LoadedSpec] = []
    by_bot: dict[str, LoadedSpec] = {}
    for path in sorted(config_dir.glob("teams/*/agents/*.yaml")):
        loaded = load_spec(config_dir, path.parents[1].name, path.stem)
        if (other := by_bot.get(loaded.bot)) is not None:
            raise SpecError(
                f"bot {loaded.bot!r} is claimed by {other.team}/{other.agent} "
                f"and {loaded.team}/{loaded.agent}"
            )
        by_bot[loaded.bot] = loaded
        out.append(loaded)
    return out
