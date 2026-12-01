"""The team file (H4): each team with its name, department and members' logins, at the path
``COWORKERS_TEAM_FILE`` names; a person is in one team at most. The development seed's is
generated from the seed (S19) and lives under ``dev/``, not in the image (R12)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator, model_validator

from coworkers_platform.management.specs import NAME, SpecError

_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)  # the file has 3,000 logins


class Team(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str
    department: str
    members: list[str]


class TeamFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal[1]
    teams: dict[str, Team]

    @field_validator("teams")
    @classmethod
    def _team_ids(cls, teams: dict[str, Team]) -> dict[str, Team]:
        for team_id in teams:
            if not NAME.match(team_id):
                raise ValueError(f"team id {team_id!r} isn't a slug")
        return teams

    @model_validator(mode="after")
    def _one_team_each(self) -> TeamFile:
        seen: dict[str, str] = {}
        for team_id, team in self.teams.items():
            for login in team.members:
                if login in seen:
                    raise ValueError(f"{login!r} is in both {seen[login]!r} and {team_id!r}")
                seen[login] = team_id
        return self


def load_teams(path: Path) -> TeamFile:
    try:
        return TeamFile.model_validate(yaml.load(path.read_bytes(), Loader=_LOADER))  # noqa: S506 - a safe loader
    except FileNotFoundError:
        raise SpecError(f"no team file at {path}") from None
    except OSError as e:  # a folder, or a file the app can't read: as bad as a broken one
        raise SpecError(f"can't read the team file at {path}: {type(e).__name__}") from e
    except (yaml.YAMLError, ValidationError) as e:
        raise SpecError(f"{path.name}: {e}") from e
