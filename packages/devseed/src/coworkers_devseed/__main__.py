"""``python -m coworkers_devseed check [dir]``; ``scripts/seed`` wraps it."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from coworkers_devseed.check import check


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/seed", description="The development seed.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("check", help="check the seed's files offline (seconds)")
    run.add_argument("dir", nargs="?", type=Path, default=Path("dev/seed"))
    args = parser.parse_args(argv)

    report = check(args.dir)
    out = sys.stdout
    for problem in report.problems:
        out.write(f"{problem}\n")
    if report.problems:
        out.write(f"{len(report.problems)} problem(s) in {args.dir}\n")
        return 1
    counts = ", ".join(f"{n} {what}" for what, n in report.counts.items())
    out.write(f"seed ok: {counts}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
