"""Remote MCP servers a team adds by config (M45): ``teams/<team>/mcp/<name>.yaml``, schema v1.

The file name is the server's name, so its tools are ``<name>.<tool>`` in specs and policy, like
the platform's own servers (M4). The file lists the only tools agents may see, each with its
risk class (M10), and says who may read the results (M23). The server's own claims about risk
or audience are never trusted: the tool gateway stamps these instead. Auth is ``none`` only
in v1; a credential from the secrets store is the next variant (F16)."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Iterable
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from coworkers_platform.management.policies import Risk
from coworkers_platform.management.specs import NAME, TOOL_PART, SpecError

# The servers the platform builds itself (tool_gateway.build_servers); a team can't shadow one.
PLATFORM_SERVERS: frozenset[str] = frozenset({"redmine", "gitea", "bookstack", "mattermost"})


def _is_address(host: str) -> bool:
    """An IP address in any form the resolver takes, ``127.1`` and ``0x7f.1`` included."""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return True
    try:
        socket.inet_aton(host)
    except OSError:
        return False
    return True


class RemoteServer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1]
    description: str
    url: str
    auth: Literal["none"] = "none"
    audience: Literal["public", "restricted"] = "restricted"
    # tool → risk class; left empty, a tool is ``external`` and asks first (M10)
    tools: dict[str, Risk | None] = Field(min_length=1)

    @field_validator("url")
    @classmethod
    def _public_https(cls, url: str) -> str:
        """HTTPS to a dotted host name: no IP literals, ``localhost`` or single-label names,
        which keeps a config off the stack's own services (``http://redmine:3000``)."""
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
        if parts.scheme != "https" or not host:
            raise ValueError(f"url {url!r} isn't https://<host>/…")
        if parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError("url carries credentials or a query; auth: none only in v1")
        if _is_address(host):
            raise ValueError(f"url {url!r} names an IP address; use a host name")
        if "." not in host or host == "localhost" or host.endswith((".localhost", ".internal")):
            raise ValueError(f"url {url!r} isn't a public host name")
        return url

    @field_validator("tools")
    @classmethod
    def _tool_names(cls, tools: dict[str, Risk | None]) -> dict[str, Risk | None]:
        for tool in tools:
            if not TOOL_PART.match(tool):
                raise ValueError(f"tool name {tool!r} has characters other than a-z 0-9 _ -")
        return tools

    def risk(self, tool: str) -> Risk:
        return self.tools[tool] or "external"


def load_remote_servers(
    config_dir: Path, team: str, names: Iterable[str]
) -> dict[str, RemoteServer]:
    """The team's remote servers among ``names`` (the servers a spec's tools name). Platform
    servers in ``names`` are skipped; any other name needs its file, or the spec can't run."""
    if not NAME.match(team):
        raise SpecError(f"bad team name: {team!r}")
    out: dict[str, RemoteServer] = {}
    for name in sorted(set(names) - PLATFORM_SERVERS):
        path = Path("teams") / team / "mcp" / f"{name}.yaml"
        out[name] = load_remote_server(config_dir, path)
    return out


def load_remote_server(config_dir: Path, path: Path) -> RemoteServer:
    """One server's file, ``path`` relative to ``config_dir``."""
    name = path.stem
    if not NAME.match(name) or name in PLATFORM_SERVERS:
        raise SpecError(f"{path}: {name!r} can't name a remote MCP server")
    try:
        raw = (config_dir / path).read_bytes()
    except FileNotFoundError:
        raise SpecError(f"no MCP server {name!r}: {path} is missing") from None
    try:
        return RemoteServer.model_validate(yaml.safe_load(raw))
    except (yaml.YAMLError, ValidationError) as e:
        raise SpecError(f"{path}: {e}") from e
