"""The migration runner's bookkeeping: order, skips, and refusing an inconsistent history."""

from pathlib import Path

import pytest

from coworkers_platform.db.migrations import Migration, MigrationError, discover, plan


def m(version: int, sql: str = "SELECT 1;") -> Migration:
    return Migration(version, f"{version:04d}_x.sql", sql)


def test_pending_migrations_come_in_order(tmp_path: Path) -> None:
    for name in ("0002_jobs.sql", "0001_events.sql", "0010_runs.sql"):
        (tmp_path / name).write_text(f"-- {name}")
    found = discover(tmp_path)
    assert [x.version for x in found] == [1, 2, 10]
    assert [x.version for x in plan(found, {1: found[0].checksum})] == [2, 10]


@pytest.mark.parametrize(
    ("available", "applied", "error"),
    [
        ([m(1, "SELECT 2;")], {1: m(1).checksum}, "changed after it was applied"),
        ([m(2)], {1: m(1).checksum, 2: m(2).checksum}, "its file is gone"),
        ([m(1), m(2), m(3)], {1: m(1).checksum, 3: m(3).checksum}, "older than applied"),
    ],
)
def test_an_inconsistent_history_stops_the_run(
    available: list[Migration], applied: dict[int, str], error: str
) -> None:
    with pytest.raises(MigrationError, match=error):
        plan(available, applied)


@pytest.mark.parametrize("names", [["1_x.sql"], ["0001_a.sql", "0001_b.sql"]])
def test_bad_file_names_are_refused(tmp_path: Path, names: list[str]) -> None:
    for name in names:
        (tmp_path / name).write_text("SELECT 1;")
    with pytest.raises(MigrationError):
        discover(tmp_path)
