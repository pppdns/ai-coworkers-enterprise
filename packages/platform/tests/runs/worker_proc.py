"""A worker in its own process, for the crash-and-resume tests (M38): it runs the queued jobs
with the fakes and exits when none is left, or dies at the crash point it's given.

Usage: worker_proc.py <database url> <config dir> <work dir> <plan> [crash point]
The fake system's calls go to <work dir>/calls.jsonl, model calls to <work dir>/model.log.
"""

import asyncio
import sys
from pathlib import Path

from fakes.redmine import FakeRedmine
from fakes.runtime import Gate, Harness
from psycopg_pool import AsyncConnectionPool


async def main(db_url: str, config_dir: str, work: str, plan: str, crash: str | None) -> None:
    gate = Gate(
        ask=frozenset({"redmine_close_issue"}),
        defer=frozenset({"redmine_create_issue"}) if plan == "late" else frozenset(),
        crash=crash,
    )
    async with AsyncConnectionPool(db_url, open=False) as pool:
        harness = Harness(
            pool,
            Path(config_dir),
            plan,
            gate=gate,
            fake=FakeRedmine(log_path=Path(work) / "calls.jsonl"),
            model_count=Path(work) / "model.log",
        )
        # A short lease when crashing, so the next worker takes the job over quickly.
        await harness.drain(lease=1.0 if crash else 30.0, wait_for_leases=10.0)


if __name__ == "__main__":
    args = sys.argv[1:]
    asyncio.run(main(*args[:4], args[4] if len(args) > 4 else None))
