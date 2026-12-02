"""Each connector's content writer (R7), by the registry's names: ``build(content, structure)``
gives the bytes it writes (deterministic, from the files alone, so a content snapshot is keyed
by them), ``write`` puts them into a tool that holds only the structure, and ``verify`` lists
what differs and probes who can read restricted content."""

from __future__ import annotations

from types import ModuleType

from coworkers_devseed.writers import bookstack, gitea, mattermost, redmine, wikijs

WRITERS: dict[str, ModuleType] = {
    "bookstack": bookstack,
    "gitea": gitea,
    "mattermost": mattermost,
    "redmine": redmine,
    "wikijs": wikijs,
}
