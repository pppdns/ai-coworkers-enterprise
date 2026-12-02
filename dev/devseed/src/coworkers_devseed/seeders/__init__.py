"""Each connector's structure seeder (R6c), by the registry's names (R4): ``seed(structure,
changes)`` writes it, reconciling both ways (a dry ``Changes`` only lists the differences), and
``probe(structure)`` asks the tool, as people inside and outside, who sees each place."""

from __future__ import annotations

from types import ModuleType

from coworkers_devseed.seeders import bookstack, gitea, mattermost, redmine, wikijs

SEEDERS: dict[str, ModuleType] = {
    "redmine": redmine,
    "gitea": gitea,
    "bookstack": bookstack,
    "mattermost": mattermost,
    "wikijs": wikijs,
}
