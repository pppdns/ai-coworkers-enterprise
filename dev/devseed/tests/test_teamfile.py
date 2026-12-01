"""The platform's team file follows the seed: ``scripts/seed check`` fails when it doesn't."""

from __future__ import annotations

from pathlib import Path

from coworkers_devseed import teamfile

SEED = Path(__file__).parents[3] / "dev" / "seed"


def test_the_team_file_must_match_the_seed(tmp_path: Path) -> None:
    path = tmp_path / "teams.yaml"
    assert teamfile.stale(SEED, path) is not None  # missing
    path.write_text(teamfile.render(SEED))
    assert teamfile.stale(SEED, path) is None
    path.write_text(path.read_text().replace("- tobias.brandt\n", ""))  # someone dropped by hand
    assert "out of date" in (teamfile.stale(SEED, path) or "")
