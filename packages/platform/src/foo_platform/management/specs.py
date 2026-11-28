"""Spec schema v1 (M2): ``teams/<team>/agents/<name>.yaml``. The folder is the team and the
file name is the agent, so neither is repeated inside. Unknown fields are rejected."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# "<server>.<tool>", the name the policy layer and the tool gateway use (M9, M4).
_TOOL = re.compile(r"^[a-z0-9_-]+\.[a-z0-9_]+$")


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


def load_spec(config_dir: Path, team: str, agent: str) -> LoadedSpec:
    if not (_NAME.match(team) and _NAME.match(agent)):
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
    return LoadedSpec(team, agent, hashlib.sha256(raw).hexdigest(), spec)
