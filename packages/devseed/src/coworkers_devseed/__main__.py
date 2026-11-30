"""``python -m coworkers_devseed <command>``; ``scripts/seed`` wraps it.

``check`` reads only the seed's files. The others work on the ``coworkers-seed`` Compose
project (``dev/compose.yaml``), never on the shared ``coworkers-dev`` stack.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import httpx

from coworkers_devseed import admins, snapshot, stack, structure
from coworkers_devseed.check import check
from coworkers_devseed.seeders import SEEDERS
from coworkers_devseed.seeders.base import Changes
from coworkers_devseed.stack import TOOLS, Tool
from coworkers_devseed.structure import Structure

SEED_DIR = Path("dev/seed")


def say(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _check(seed_dir: Path) -> int:
    report = check(seed_dir)
    out = sys.stdout
    for problem in report.problems:
        out.write(f"{problem}\n")
    if report.problems:
        out.write(f"{len(report.problems)} problem(s) in {seed_dir}\n")
        return 1
    counts = ", ".join(f"{n} {what}" for what, n in report.counts.items())
    out.write(f"seed ok: {counts}\n")
    return 0


def _tools(names: list[str]) -> list[Tool]:
    if unknown := [n for n in names if n not in TOOLS]:
        raise stack.StackError(
            f"no such connector: {', '.join(unknown)} (any of {', '.join(TOOLS)})"
        )
    return [TOOLS[n] for n in names] if names else list(TOOLS.values())


STAGE = "structure"  # R7 adds content on top


def _structure() -> Structure:
    try:
        return structure.load(SEED_DIR)
    except structure.StructureError as e:
        raise stack.StackError(f"{e}; run `scripts/seed check`") from e


def _up(tools: list[Tool]) -> int:
    """Start the tools with the company's structure. One without volumes (or whose restore was
    cut short) is restored from its snapshot when one matches. Any other is set up and seeded:
    a run changes only what differs from the files, and a snapshot is saved where none matches."""
    started = time.monotonic()
    s = _structure()
    data = s.canonical()
    digests = {t.connector: snapshot.fingerprint(t, STAGE, data) for t in tools}
    restored: set[str] = set()
    for tool in tools:
        snap = snapshot.find(tool, STAGE, digests[tool.connector])
        if snap is not None and (not stack.has_volumes(tool) or snapshot.interrupted(tool)):
            snapshot.load(tool, snap)
            restored.add(tool.connector)
    stack.up([x for t in tools for x in t.services])
    for tool in tools:
        digest = digests[tool.connector]
        if tool.connector in restored:
            if not admins.ready(tool):
                raise stack.StackError(f"{tool.connector}: restored, but the admin can't sign in")
            say(f"{tool.connector}: restored from its snapshot, {tool.url}")
            continue
        fresh = snapshot.find(tool, STAGE, digest) is None
        admins.ensure(tool, s.domain, again=fresh)
        changes = Changes()
        SEEDERS[tool.connector].seed(s, changes)
        what = "seeded: " + (changes.summary() if changes.any else "nothing to change")
        if fresh:
            snapshot.save(tool, STAGE, digest)
            what += "; snapshot saved"
        say(f"{tool.connector}: {what}, {tool.url}")
    say(f"up in {time.monotonic() - started:.0f} s")
    return 0


def _verify(tools: list[Tool]) -> int:
    """Each tool matches the files (a dry run finds nothing to change), and asked as people
    inside and outside, each restricted place shows only to its audience."""
    s = _structure()
    failed = False
    for tool in tools:
        changes = Changes(dry_run=True)
        seeder = SEEDERS[tool.connector]
        seeder.seed(s, changes)
        probes = seeder.probe(s)
        bad = [p for p in probes if not p.passed]
        say(
            f"{tool.connector}: {len(changes.diff)} difference(s), {len(probes) - len(bad)}/{len(probes)} probes passed"
        )
        for line in [*changes.diff, *(str(p) for p in bad)]:
            say(f"  {line}")
        failed = failed or changes.any or bool(bad)
    say("seed verify failed" if failed else "seed verified")
    return 1 if failed else 0


def _snapshot(tools: list[Tool]) -> int:
    data = _structure().canonical()
    for tool in tools:
        if not admins.ready(tool):
            raise stack.StackError(f"{tool.connector} isn't set up; run `scripts/seed up` first")
        path = snapshot.save(tool, STAGE, snapshot.fingerprint(tool, STAGE, data))
        say(f"{tool.connector}: saved {path}")
    return 0


def _restore(tools: list[Tool]) -> int:
    started = time.monotonic()
    data = _structure().canonical()
    found = [(t, snapshot.find(t, STAGE, snapshot.fingerprint(t, STAGE, data))) for t in tools]
    if missing := [t.connector for t, snap in found if snap is None]:
        raise stack.StackError(f"no snapshot for the current inputs of: {', '.join(missing)}")
    for tool, snap in found:
        if snap is not None:
            snapshot.load(tool, snap)
    stack.up([x for t in tools for x in t.services])
    say(f"restored {', '.join(t.connector for t in tools)} in {time.monotonic() - started:.0f} s")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/seed", description="The development seed.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("check", help="check the seed's files offline (seconds)")
    run.add_argument("dir", nargs="?", type=Path, default=SEED_DIR)
    for name, text in (
        ("up", "start the seed's tools with the company's structure; restore or seed each one"),
        (
            "verify",
            "check each tool matches the files and shows restricted places to their audience only",
        ),
        ("snapshot", "save the tools' volumes to the snapshot cache"),
        ("restore", "replace the tools' volumes with their snapshots"),
    ):
        cmd = commands.add_parser(name, help=text)
        cmd.add_argument("connector", nargs="*", help=f"any of {', '.join(TOOLS)}; all by default")
    commands.add_parser("down", help="remove the seed's tools and their volumes (snapshots stay)")
    args = parser.parse_args(argv)

    try:
        match args.command:
            case "check":
                return _check(args.dir)
            case "up":
                return _up(_tools(args.connector))
            case "verify":
                return _verify(_tools(args.connector))
            case "snapshot":
                return _snapshot(_tools(args.connector))
            case "restore":
                return _restore(_tools(args.connector))
            case "down":
                stack.compose("down", "--volumes", "--remove-orphans")
                say(
                    f"removed {stack.PROJECT} and its volumes; snapshots stay in {snapshot.cache_root()}"
                )
                return 0
    except stack.StackError as e:
        sys.stderr.write(f"error: {e}\n")
        return 1
    except httpx.HTTPError as e:
        sys.stderr.write(f"error: a tool didn't answer: {e!r}\n")
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
