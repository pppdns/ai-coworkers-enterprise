"""Forward-only SQL migrations (M43): numbered files, applied in order, each recorded once.

Files are ``NNNN_description.sql`` in ``coworkers_platform/db/migrations/``. Each runs in its own
transaction together with its row in ``schema_migrations``. An advisory lock lets only one
process migrate at a time. A file that was applied and later edited stops the run: write a
new migration instead.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

import psycopg

MIGRATIONS_DIR = Path(str(files("coworkers_platform.db") / "migrations"))
_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
# Any constant works; it only has to be the same in every process.
_LOCK_ID = 7_301_948_812


class MigrationError(Exception):
    pass


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode()).hexdigest()


def discover(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    found: dict[int, Migration] = {}
    for path in sorted(directory.glob("*.sql")):
        m = _NAME.match(path.name)
        if not m:
            raise MigrationError(f"bad migration file name: {path.name} (want NNNN_name.sql)")
        version = int(m.group(1))
        if version in found:
            raise MigrationError(f"two migrations numbered {version:04d}")
        found[version] = Migration(version, path.name, path.read_text())
    return [found[v] for v in sorted(found)]


def plan(available: list[Migration], applied: dict[int, str]) -> list[Migration]:
    """The migrations still to apply, after checking the history is consistent.

    ``applied`` maps each recorded version to its checksum.
    """
    by_version = {m.version: m for m in available}
    for version, checksum in applied.items():
        m = by_version.get(version)
        if m is None:
            raise MigrationError(f"migration {version:04d} was applied but its file is gone")
        if m.checksum != checksum:
            raise MigrationError(f"{m.name} changed after it was applied; add a new migration")
    pending = [m for m in available if m.version not in applied]
    newest = max(applied, default=0)
    if pending and pending[0].version < newest:
        raise MigrationError(
            f"{pending[0].name} is older than applied migration {newest:04d}; renumber it"
        )
    return pending


_BOOKKEEPING = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    integer PRIMARY KEY,
    name       text NOT NULL,
    checksum   text NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
)
"""


async def migrate(database_url: str, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply pending migrations; return the names applied (empty when up to date)."""
    available = discover(directory)
    async with await psycopg.AsyncConnection.connect(database_url, autocommit=True) as conn:
        await conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK_ID,))
        try:
            await conn.execute(_BOOKKEEPING)
            cur = await conn.execute("SELECT version, checksum FROM schema_migrations")
            applied = {v: c for v, c in await cur.fetchall()}
            pending = plan(available, applied)
            for m in pending:
                async with conn.transaction():
                    await conn.execute(m.sql.encode())
                    await conn.execute(
                        "INSERT INTO schema_migrations (version, name, checksum)"
                        " VALUES (%s, %s, %s)",
                        (m.version, m.name, m.checksum),
                    )
            return [m.name for m in pending]
        finally:
            await conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_ID,))
