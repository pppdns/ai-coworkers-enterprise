"""The content writers' offline half (R7): every writer builds its payload from the real seed,
and every repo's history builds with git, so a merge that would conflict or a file deleted
before it exists fails here instead of in the middle of `scripts/seed up`."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from coworkers_devseed import content, structure
from coworkers_devseed.writers import WRITERS
from coworkers_devseed.writers import gitea as git_writer

SEED = Path(__file__).parents[3] / "dev" / "seed"
DAY = datetime(2026, 11, 30, tzinfo=UTC)


@pytest.fixture(scope="module")
def seed() -> tuple[content.Content, structure.Structure]:
    s = structure.load(SEED)
    return content.load(SEED, s.org, DAY), s


@pytest.mark.parametrize("connector", sorted(WRITERS))
def test_every_writer_builds_the_same_payload_twice(
    seed: tuple[content.Content, structure.Structure], connector: str
) -> None:
    c, s = seed
    assert WRITERS[connector].build(c, s) == WRITERS[connector].build(c, s)


def test_every_repos_history_builds(
    seed: tuple[content.Content, structure.Structure], tmp_path: Path
) -> None:
    c, s = seed
    for key, repo in git_writer._plan(c, s).items():
        built = git_writer._history(c, repo, tmp_path / key)
        merged = [p["number"] for p in repo["pulls"] if p["state"] == "merged"]
        assert all("merge" in built["prs"][n] for n in merged), key
