"""Platform-agent config from ``agents/`` (M2, M41): specs, policy files, the team file and
teams' remote MCP servers (M45). The loader takes a directory, the one in the app image."""

from coworkers_platform.management.policies import (
    Effect,
    PolicyFile,
    PolicyLayers,
    Risk,
    Rule,
    load_policies,
)
from coworkers_platform.management.remote import (
    PLATFORM_SERVERS,
    RemoteServer,
    load_remote_server,
    load_remote_servers,
)
from coworkers_platform.management.specs import (
    Limits,
    LoadedSpec,
    Spec,
    SpecError,
    list_specs,
    load_spec,
)
from coworkers_platform.management.teams import Team, TeamFile, load_teams

__all__ = [
    "PLATFORM_SERVERS",
    "Effect",
    "Limits",
    "LoadedSpec",
    "PolicyFile",
    "PolicyLayers",
    "RemoteServer",
    "Risk",
    "Rule",
    "Spec",
    "SpecError",
    "Team",
    "TeamFile",
    "list_specs",
    "load_policies",
    "load_remote_server",
    "load_remote_servers",
    "load_spec",
    "load_teams",
]
