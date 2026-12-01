"""The platform's team file (``dev/team-file.yaml``, H4) for the development seed (R8b).

The platform reads who is in which team from the file ``COWORKERS_TEAM_FILE`` names, when no
connector is the directory (D33); it's development data, so it isn't in the image (R12). For the seed's company it's generated
from ``people.yaml`` and ``teams.yaml``: its current people, in the teams that still exist.
``scripts/seed teams`` writes it; ``scripts/seed check`` fails when it's out of date.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from coworkers_devseed import structure
from coworkers_devseed.model import Teams

TEAM_FILE = Path("dev/team-file.yaml")
HEADER = """\
# The team file (H4): who is in which team, for the development seed's company (dev/seed/).
# Generated from dev/seed/people.yaml and teams.yaml by `scripts/seed teams`; edit those, not
# this file. `scripts/seed check` fails when it's out of date. A person is in one team at most.
"""


def render(seed_dir: Path) -> str:
    """The team file's text for the seed in ``seed_dir``."""
    s = structure.load(seed_dir)
    departments = {
        t.key: t.department
        for t in Teams.model_validate(yaml.safe_load((seed_dir / "teams.yaml").read_text())).teams
    }
    teams = {
        t.key: {"name": t.name, "department": departments[t.key], "members": sorted(t.members)}
        for t in s.teams
    }
    body = yaml.safe_dump({"version": 1, "teams": teams}, sort_keys=False, width=100)
    return HEADER + body


def stale(seed_dir: Path, path: Path = TEAM_FILE) -> str | None:
    """Why ``path`` doesn't match the seed, or None when it does."""
    if not path.exists():
        return f"{path} is missing: run scripts/seed teams"
    if path.read_text() != render(seed_dir):
        return f"{path} is out of date with {seed_dir}: run scripts/seed teams"
    return None
