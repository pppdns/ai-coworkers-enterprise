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
import yaml
from pydantic import ValidationError

from coworkers_devseed import admins, snapshot, stack
from coworkers_devseed.check import check
from coworkers_devseed.model import Company
from coworkers_devseed.stack import TOOLS, Tool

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


def _domain() -> str:
    company = Company.model_validate(yaml.safe_load((SEED_DIR / "company.yaml").read_text()))
    return company.domain


def _tools(names: list[str]) -> list[Tool]:
    if unknown := [n for n in names if n not in TOOLS]:
        raise stack.StackError(
            f"no such connector: {', '.join(unknown)} (any of {', '.join(TOOLS)})"
        )
    return [TOOLS[n] for n in names] if names else list(TOOLS.values())


def _up(tools: list[Tool]) -> int:
    """Start the tools. One without volumes is first restored from its snapshot, if one
    matches. A tool with no matching snapshot is set up again (each step only makes what's
    missing) before one is saved, so a snapshot always reflects its code; one with a matching
    snapshot only gets its admin if that's missing."""
    started = time.monotonic()
    digests = {t.connector: snapshot.fingerprint(t, "admin") for t in tools}
    restored: set[str] = set()
    for tool in tools:
        snap = snapshot.find(tool, "admin", digests[tool.connector])
        if snap is not None and (not stack.has_volumes(tool) or snapshot.interrupted(tool)):
            snapshot.load(tool, snap)
            restored.add(tool.connector)
    stack.up([s for t in tools for s in t.services])
    domain = _domain()
    for tool in tools:
        digest = digests[tool.connector]
        if tool.connector in restored:
            if not admins.ready(tool):
                raise stack.StackError(f"{tool.connector}: restored, but the admin can't sign in")
            what = "restored from its snapshot"
        elif snapshot.find(tool, "admin", digest) is None:
            ran = admins.ensure(tool, domain, again=True)
            snapshot.save(tool, "admin", digest)
            what = ("set up" if ran else "ready") + ", snapshot saved"
        else:
            what = "set up" if admins.ensure(tool, domain) else "ready"
        say(f"{tool.connector}: {what}, {tool.url}")
    say(f"up in {time.monotonic() - started:.0f} s")
    return 0


def _snapshot(tools: list[Tool]) -> int:
    for tool in tools:
        if not admins.ready(tool):
            raise stack.StackError(f"{tool.connector} isn't set up; run `scripts/seed up` first")
        path = snapshot.save(tool, "admin", snapshot.fingerprint(tool, "admin"))
        say(f"{tool.connector}: saved {path}")
    return 0


def _restore(tools: list[Tool]) -> int:
    started = time.monotonic()
    found = [(t, snapshot.find(t, "admin", snapshot.fingerprint(t, "admin"))) for t in tools]
    if missing := [t.connector for t, snap in found if snap is None]:
        raise stack.StackError(f"no snapshot for the current inputs of: {', '.join(missing)}")
    for tool, snap in found:
        if snap is not None:
            snapshot.load(tool, snap)
    stack.up([s for t in tools for s in t.services])
    say(f"restored {', '.join(t.connector for t in tools)} in {time.monotonic() - started:.0f} s")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/seed", description="The development seed.")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("check", help="check the seed's files offline (seconds)")
    run.add_argument("dir", nargs="?", type=Path, default=SEED_DIR)
    for name, text in (
        ("up", "start the seed's tools; restore or set up each one"),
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
    except (ValidationError, yaml.YAMLError) as e:
        sys.stderr.write(f"error: {SEED_DIR}/company.yaml: {e}\n")
        return 1
    except httpx.HTTPError as e:
        sys.stderr.write(f"error: a tool didn't answer: {e!r}\n")
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
