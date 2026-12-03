"""What the console's read-only pages show (R16b): the agents, the connectors and the policy, as
the api and the worker resolve them. Only names, settings that aren't secret and counts reach a
page: never a credential, a password or a token (D13). Each connector's fields are picked here
by name, so a secret setting added later stays out unless someone adds it on purpose."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from psycopg import AsyncConnection

from coworkers_platform import connectors
from coworkers_platform.management import LoadedSpec, Rule, SpecError, list_specs, load_policies
from coworkers_platform.secrets import SecretsStore


@dataclass(frozen=True)
class AgentRow:
    team: str
    agent: str
    bot: str
    model: str
    description: str
    owner: str | None
    company_wide: bool
    version: str
    off: str | None  # why it's off, or None when it's on
    tools: dict[str, list[str]]  # connector → its tools the agent has, of the ready connectors


@dataclass(frozen=True)
class ConnectorRow:
    name: str
    type: str
    access: str
    tools: int  # how many tools its MCP server has
    enabled: bool
    ready: bool  # its credential is in the secrets store: the bootstrap set it up
    chat: bool
    url: str | None = None
    public_url: str | None = None
    match_by: str | None = None
    overrides: int = 0  # people whose account here ACCOUNTS names
    bot_groups: dict[str, list[str]] = field(default_factory=dict)
    bots: dict[str, str] = field(default_factory=dict)  # bot → its account the bootstrap made
    apps: bool = False  # a hosted tool's bots are apps the operator installed (R19)


@dataclass(frozen=True)
class PolicyRow:
    layer: str  # "company", or a team
    rules: list[Rule] | None  # None: a team with no policy file, whose agents have no tools
    error: str | None = None


def _without_userinfo(url: str | None) -> str | None:
    """``url`` without a ``user:password@`` part, which a setting may carry."""
    if not url:
        return url
    parts = urlsplit(url)
    host = parts.netloc.rsplit("@", 1)[-1]
    return urlunsplit(parts._replace(netloc=host))


def _agent(loaded: LoadedSpec) -> AgentRow:
    tools: dict[str, list[str]] = {}
    for name in loaded.tools:
        connector, _, tool = name.partition(".")
        tools.setdefault(connector, []).append(tool)
    spec = loaded.spec
    return AgentRow(
        team=loaded.team,
        agent=loaded.agent,
        bot=loaded.bot,
        model=spec.model,
        description=spec.description,
        owner=spec.owner,
        company_wide=loaded.company_wide,
        version=loaded.version,
        off=loaded.off,
        tools=tools,
    )


async def ready(
    conn: AsyncConnection, store: SecretsStore, enabled: connectors.Enabled
) -> set[str]:
    """The enabled connectors whose credential is stored; the credentials themselves stay here."""
    return set(await connectors.ready(conn, store, enabled))


def agents(config_dir: Path, ready_connectors: set[str]) -> list[AgentRow]:
    """Every agent, on or off with the reason, against the ready connectors, as the api and the
    worker resolve them. ``SpecError`` when the specs don't load."""
    specs = list_specs(config_dir, connectors.catalog(ready_connectors))
    return [_agent(s) for s in specs]


async def connector_rows(
    conn: AsyncConnection, enabled: connectors.Enabled, ready_connectors: set[str]
) -> list[ConnectorRow]:
    rows = []
    for c in connectors.CONNECTORS:
        row = ConnectorRow(
            name=c.name,
            type=c.type,
            access=c.access,
            tools=len(c.risks),
            enabled=c.name in enabled,
            ready=c.name in ready_connectors,
            chat=c.chat is not None,
            apps=c.bot_apps is not None,
        )
        if (cfg := enabled.get(c.name)) is not None:
            row = replace(
                row,
                url=_without_userinfo(cfg.url),
                public_url=_without_userinfo(cfg.public_url),
                match_by=None if c.chat else cfg.match_by,
                overrides=len(cfg.accounts),
                bot_groups=dict(cfg.bot_groups),
                bots=await connectors.bots.made(conn, c.name),
            )
        rows.append(row)
    return rows


def policies(config_dir: Path) -> list[PolicyRow]:
    """The company layer, then each team's, as ``load_policies`` reads them for a run (M9)."""
    teams_dir = config_dir / "teams"
    teams = sorted(p.name for p in teams_dir.iterdir() if p.is_dir()) if teams_dir.is_dir() else []
    company: PolicyRow | None = None
    rows = []
    for team in teams:
        try:
            layers = load_policies(config_dir, team)
        except SpecError as e:
            rows.append(PolicyRow(team, None, str(e)))
            continue
        company = company or PolicyRow("company", list(layers.company.rules))
        rows.append(PolicyRow(team, list(layers.team.rules) if layers.team else None))
    return [company, *rows] if company else rows
