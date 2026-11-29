"""Platform-agent config from the config repo (M2, S7, M41): specs, policy files, the team
file and teams' remote MCP servers (M45). Before MS5 it reads ``config-repo/`` directly; the
loader takes a directory, so the Gitea checkout drops in later."""

from foo_platform.management.policies import (
    Effect,
    PolicyFile,
    PolicyLayers,
    Risk,
    Rule,
    load_policies,
)
from foo_platform.management.remote import (
    PLATFORM_SERVERS,
    RemoteServer,
    load_remote_server,
    load_remote_servers,
)
from foo_platform.management.specs import Limits, LoadedSpec, Spec, SpecError, list_specs, load_spec
from foo_platform.management.teams import Team, TeamFile, load_teams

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
