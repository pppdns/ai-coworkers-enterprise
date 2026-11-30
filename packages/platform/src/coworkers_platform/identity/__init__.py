"""Who a run acts for (H8, M8), and which team a person is in (H4).

Team lookup reads the frozen team file (S19) and calls no system, so it never goes through the
tool gateway (M43). A run's team is its agent's owning team; the requester's own team only
decides whether policy treats them as a member of it (M9).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from coworkers_platform.management import TeamFile, load_teams
from coworkers_platform.management.teams import TEAMS_FILE


@dataclass(frozen=True)
class Principal:
    """The requester, the agent and its owning team. A scheduled run has no requester."""

    requester: str | None
    agent: str
    team: str


class TeamDirectory:
    """One entry point for a person's team (H4)."""

    def __init__(self, team_file: TeamFile) -> None:
        self._team_of = {
            login: team_id for team_id, team in team_file.teams.items() for login in team.members
        }

    def team_of(self, login: str) -> str | None:
        """The person's team, or ``None`` for someone who isn't in the file."""
        return self._team_of.get(login)

    def is_member(self, principal: Principal) -> bool:
        """Whether policy treats the requester as a member of the run's team (M9). A run
        without a requester, such as a scheduled one, counts as a member (M8)."""
        if principal.requester is None:
            return True
        return self.team_of(principal.requester) == principal.team


_cache: dict[Path, tuple[int, TeamDirectory]] = {}


def team_directory(config_dir: Path) -> TeamDirectory:
    """The team file's directory, read again only when the file changed."""
    path = config_dir / TEAMS_FILE
    mtime = path.stat().st_mtime_ns if path.exists() else -1
    cached = _cache.get(path)
    if cached is None or cached[0] != mtime:
        cached = (mtime, TeamDirectory(load_teams(config_dir)))
        _cache[path] = cached
    return cached[1]


__all__ = ["Principal", "TeamDirectory", "team_directory"]
