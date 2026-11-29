"""Platform-agent config from the config repo (M2, S7, M41): specs, policy files and the team
file. Before MS5 it reads ``config-repo/`` directly; the loader takes a directory, so the Gitea
checkout drops in later."""

from foo_platform.management.policies import (
    Effect,
    PolicyFile,
    PolicyLayers,
    Risk,
    Rule,
    load_policies,
)
from foo_platform.management.specs import Limits, LoadedSpec, Spec, SpecError, list_specs, load_spec
from foo_platform.management.teams import Team, TeamFile, load_teams

__all__ = [
    "Effect",
    "Limits",
    "LoadedSpec",
    "PolicyFile",
    "PolicyLayers",
    "Risk",
    "Rule",
    "Spec",
    "SpecError",
    "Team",
    "TeamFile",
    "list_specs",
    "load_policies",
    "load_spec",
    "load_teams",
]
