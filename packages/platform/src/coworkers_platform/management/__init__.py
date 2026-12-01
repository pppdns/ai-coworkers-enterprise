"""Platform-agent config from ``agents/`` (M2, M41): specs, policy files and the team file.
The loader takes a directory, the one in the app image."""

from coworkers_platform.management.policies import (
    Effect,
    PolicyFile,
    PolicyLayers,
    Risk,
    Rule,
    load_policies,
)
from coworkers_platform.management.specs import (
    BotRule,
    Catalog,
    ConnectorType,
    Limits,
    LoadedSpec,
    Spec,
    SpecError,
    list_specs,
    load_spec,
)
from coworkers_platform.management.teams import Team, TeamFile, load_teams

__all__ = [
    "BotRule",
    "Catalog",
    "ConnectorType",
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
