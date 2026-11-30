"""Policy files, rule format v1 (M9): ``company/policy.yaml`` and ``teams/<team>/policy.yaml``.

The engine that evaluates them is ``policy``; this module only reads and validates them. The
third layer, the agent's, is its spec's ``tools`` list (M2).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from coworkers_platform.management.specs import NAME, SpecError

# The risk classes a tool declares in its MCP metadata (M10).
Risk = Literal["read", "write", "hard_write", "external"]
Effect = Literal["allow", "ask", "deny"]

COMPANY_POLICY = Path("company") / "policy.yaml"
_PATTERN = re.compile(r"^[a-z0-9_.*-]+$")


class Rule(BaseModel):
    """Matches on tool name patterns, and optionally on risk classes and the requester; a
    left-out ``risk`` or ``requester`` matches any."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    tools: list[str] = Field(min_length=1)  # patterns such as "redmine.*"
    risk: list[Risk] | None = None
    requester: Literal["member", "anyone"] | None = None
    effect: Effect

    @field_validator("tools")
    @classmethod
    def _patterns(cls, tools: list[str]) -> list[str]:
        for pattern in tools:
            if not _PATTERN.match(pattern):
                raise ValueError(
                    f"tool pattern {pattern!r} has characters other than a-z 0-9 _ . * -"
                )
        return tools


class PolicyFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal[1]
    rules: list[Rule]


@dataclass(frozen=True)
class PolicyLayers:
    """The company and team layers for one team. A team with no policy file has no tools."""

    company: PolicyFile
    team: PolicyFile | None


def _load(config_dir: Path, path: Path) -> PolicyFile:
    try:
        return PolicyFile.model_validate(yaml.safe_load((config_dir / path).read_bytes()))
    except (yaml.YAMLError, ValidationError) as e:
        raise SpecError(f"{path}: {e}") from e


def load_policies(config_dir: Path, team: str) -> PolicyLayers:
    if not NAME.match(team):
        raise SpecError(f"bad team name: {team!r}")
    if not (config_dir / COMPANY_POLICY).is_file():
        raise SpecError(f"no company policy at {COMPANY_POLICY}")
    team_path = Path("teams") / team / "policy.yaml"
    team_file = _load(config_dir, team_path) if (config_dir / team_path).is_file() else None
    return PolicyLayers(_load(config_dir, COMPANY_POLICY), team_file)
