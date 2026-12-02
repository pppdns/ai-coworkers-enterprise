"""Who a run acts for (H8, M8), their account in each tool (D38), and which team a person is in
(H4).

A person is known by their chat login everywhere in the platform; ``Accounts`` maps it to their
account in one connector's tool, which the connectors implement (D38). A person's teams come
from a ``Directory`` (D33): a connector named as the directory, read as the shared account and
never through the tool gateway (M43), or else the team file (S19), or else nobody has a team. A run's team is its agent's
owning team; the requester's own teams only decide whether policy treats them as a member of it
(M9).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from coworkers_platform.management import TeamFile, load_teams


@dataclass(frozen=True)
class Principal:
    """The requester, the agent and its owning team. A scheduled run has no requester, and acts
    as the agent's bot's own account (D40)."""

    requester: str | None
    agent: str
    team: str


class AccountError(Exception):
    """A person's account in a tool couldn't be looked up just now."""


class Accounts(Protocol):
    """A person's account in each connector's tool (D38)."""

    async def account(self, connector: str, login: str) -> str | None:
        """The account ``login`` (a chat login) has in ``connector``'s tool, or ``None`` when
        they have none there. Raises ``AccountError`` when the tool can't be asked."""
        ...

    async def bot_account(self, connector: str, bot: str) -> str | None:
        """The bot's own account in ``connector``'s tool, which a run nobody asked for acts as
        (D40), or ``None`` when it has none there."""
        ...


class SameLogin:
    """Every person and bot has the same login in every tool: the mapping tests and fakes use."""

    async def account(self, connector: str, login: str) -> str | None:
        return login

    async def bot_account(self, connector: str, bot: str) -> str | None:
        return bot


class DirectoryError(Exception):
    """The directory couldn't be read just now."""


class Directory(Protocol):
    """Where a person's teams come from (D33, H4)."""

    async def teams_of(self, login: str) -> frozenset[str]:
        """The teams ``login`` (a chat login) is in, empty for someone in none. Raises
        ``DirectoryError`` when the directory can't be asked."""
        ...

    async def aclose(self) -> None:
        """Release what it holds open, such as an HTTP client."""
        ...


async def is_member(principal: Principal, directory: Directory) -> bool:
    """Whether policy treats the requester as a member of the run's team (M9). A run without a
    requester, such as a scheduled one, counts as a member (M8)."""
    if principal.requester is None:
        return True
    return principal.team in await directory.teams_of(principal.requester)


class TeamFileDirectory:
    """The team file (``COWORKERS_TEAM_FILE``) as the directory, when no connector is named as
    one; with no file, nobody is in a team, which fails closed (D33). A file that doesn't load is
    a ``SpecError``, as a spec that doesn't is."""

    def __init__(self, team_file: Path | None) -> None:
        self._team_file = team_file

    async def teams_of(self, login: str) -> frozenset[str]:
        if self._team_file is None:
            return frozenset()
        team = team_directory(self._team_file).team_of(login)
        return frozenset({team} if team else ())

    async def aclose(self) -> None:
        pass


class TeamDirectory:
    """The team file's people, each in one team at most (H4)."""

    def __init__(self, team_file: TeamFile) -> None:
        self._team_of = {
            login: team_id for team_id, team in team_file.teams.items() for login in team.members
        }

    def team_of(self, login: str) -> str | None:
        """The person's team, or ``None`` for someone who isn't in the file."""
        return self._team_of.get(login)


_cache: dict[Path, tuple[int, TeamDirectory]] = {}


def team_directory(path: Path) -> TeamDirectory:
    """The team file's directory, read again only when the file changed."""
    mtime = path.stat().st_mtime_ns if path.exists() else -1
    cached = _cache.get(path)
    if cached is None or cached[0] != mtime:
        cached = (mtime, TeamDirectory(load_teams(path)))
        _cache[path] = cached
    return cached[1]


__all__ = [
    "AccountError",
    "Accounts",
    "Directory",
    "DirectoryError",
    "Principal",
    "SameLogin",
    "TeamDirectory",
    "TeamFileDirectory",
    "is_member",
    "team_directory",
]
