"""``python -m coworkers_devseed <command>``; ``scripts/seed`` wraps it.

``check`` reads only the seed's files. The others work on the ``coworkers-seed`` Compose
project (``dev/compose.yaml``), never on the shared ``coworkers-dev`` stack.
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from coworkers_devseed import admins, content, snapshot, stack, structure
from coworkers_devseed.check import check
from coworkers_devseed.content import Content
from coworkers_devseed.seeders import SEEDERS
from coworkers_devseed.seeders.base import Changes
from coworkers_devseed.stack import TOOLS, Tool
from coworkers_devseed.structure import Structure
from coworkers_devseed.writers import WRITERS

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


STRUCTURE, CONTENT = snapshot.STRUCTURE, snapshot.CONTENT


def _structure() -> Structure:
    try:
        return structure.load(SEED_DIR)
    except structure.StructureError as e:
        raise stack.StackError(f"{e}; run `scripts/seed check`") from e


@dataclass
class _Plan:
    """What each tool needs: the hashes of its stages and the content it writes."""

    s: Structure
    data: bytes  # the structure's canonical bytes
    content: Content | None
    structure_digest: dict[str, str]
    content_digest: dict[str, str]  # only for tools with a content writer, at the content stage


def _plan(tools: list[Tool], stage: str) -> _Plan:
    s = _structure()
    data = s.canonical()
    c = content.load(SEED_DIR, s.org) if stage == CONTENT else None
    sd = {t.connector: snapshot.fingerprint(t, STRUCTURE, data) for t in tools}
    cd = {}
    if c is not None:
        for t in tools:
            if t.connector in WRITERS:
                built = WRITERS[t.connector].build(c, s)
                cd[t.connector] = snapshot.fingerprint(t, CONTENT, data + b"\0" + built)
    return _Plan(s, data, c, sd, cd)


def _up(tools: list[Tool], stage: str) -> int:
    """Start the tools with the company's structure and, at the content stage, its content.

    Structure (R6): a tool without volumes (or whose restore was cut short) is restored from its
    snapshot when one matches; any other is set up and seeded, changing only what differs from
    the files, and a snapshot is saved where none matches.

    Content (R7): never reconciled. A tool already holding this content stays; else its content
    snapshot is restored; else it's put back to the bare structure (its snapshot, or empty
    volumes seeded again), the content is written and a content snapshot saved."""
    started = time.monotonic()
    p = _plan(tools, stage)
    done: dict[str, str] = {}  # connector → what was done, for tools that need nothing more
    restored: set[str] = set()  # structure restored, content still to write
    for tool in tools:
        name = tool.connector
        empty = not stack.has_volumes(tool) or snapshot.interrupted(tool)
        held = snapshot.state(tool)
        sdig = p.structure_digest[name]
        if name in p.content_digest:
            cdig = p.content_digest[name]
            if not empty and held == f"{CONTENT}:{cdig}":
                done[name] = "content up to date"
                continue
            if (snap := snapshot.find(tool, CONTENT, cdig)) is not None:
                snapshot.load(tool, snap)
                done[name] = "restored its content snapshot"
                continue
            if held == f"{STRUCTURE}:{sdig}" and not empty:
                continue  # the bare structure already; seeding checks it
            if (snap := snapshot.find(tool, STRUCTURE, sdig)) is not None:
                snapshot.load(tool, snap)
                restored.add(name)
            elif not empty:
                stack.remove(tool)  # holds something else; start again from empty
                snapshot.mark(tool, None)
        elif empty and (snap := snapshot.find(tool, STRUCTURE, sdig)) is not None:
            snapshot.load(tool, snap)
            done[name] = "restored its structure snapshot"
    stack.up([x for t in tools for x in t.services])
    for tool in tools:
        name = tool.connector
        if (name in done or name in restored) and not admins.ready(tool):
            raise stack.StackError(f"{name}: restored, but the admin can't sign in")
        if name in done:
            say(f"{name}: {done[name]}, {tool.url}")
            continue
        what = []
        if name not in restored:
            what.append(_seed_structure(tool, p))
        if name in p.content_digest and p.content is not None:
            what.append(WRITERS[name].write(p.content, p.s))
            snapshot.save(tool, CONTENT, p.content_digest[name])
            what.append("content snapshot saved")
        say(f"{name}: {'; '.join(what)}, {tool.url}")
    say(f"up in {time.monotonic() - started:.0f} s")
    return 0


def _seed_structure(tool: Tool, p: _Plan) -> str:
    digest = p.structure_digest[tool.connector]
    fresh = snapshot.find(tool, STRUCTURE, digest) is None
    admins.ensure(tool, p.s.domain, again=fresh)
    changes = Changes()
    SEEDERS[tool.connector].seed(p.s, changes)
    what = "seeded: " + (changes.summary() if changes.any else "nothing to change")
    if fresh:
        snapshot.save(tool, STRUCTURE, digest)
        what += "; snapshot saved"
    elif changes.any:
        snapshot.mark(tool, None)  # changed by hand since, or holding content: unknown now
    return what


def _verify(tools: list[Tool]) -> int:
    """Each tool matches the files (a dry run finds nothing to change), and asked as people
    inside and outside, each restricted place shows only to its audience. A tool with content
    also matches its content files, and its restricted content shows only to its audience."""
    p = _plan(tools, CONTENT)
    failed = False
    for tool in tools:
        changes = Changes(dry_run=True)
        seeder = SEEDERS[tool.connector]
        seeder.seed(p.s, changes)
        diff, probes = list(changes.diff), seeder.probe(p.s)
        if tool.connector in WRITERS and p.content is not None:
            more, content_probes = WRITERS[tool.connector].verify(p.content, p.s)
            diff += more
            probes += content_probes
        bad = [x for x in probes if not x.passed]
        say(
            f"{tool.connector}: {len(diff)} difference(s), {len(probes) - len(bad)}/{len(probes)} probes passed"
        )
        for line in [*diff, *(str(x) for x in bad)]:
            say(f"  {line}")
        failed = failed or bool(diff) or bool(bad)
    say("seed verify failed" if failed else "seed verified")
    return 1 if failed else 0


def _top(tool: Tool, p: _Plan) -> tuple[str, str]:
    """The stage and hash a tool's snapshot is saved under: its content's if it has a writer."""
    if tool.connector in p.content_digest:
        return CONTENT, p.content_digest[tool.connector]
    return STRUCTURE, p.structure_digest[tool.connector]


def _snapshot(tools: list[Tool]) -> int:
    p = _plan(tools, CONTENT)
    for tool in tools:
        if not admins.ready(tool):
            raise stack.StackError(f"{tool.connector} isn't set up; run `scripts/seed up` first")
        path = snapshot.save(tool, *_top(tool, p))
        say(f"{tool.connector}: saved {path}")
    return 0


def _restore(tools: list[Tool]) -> int:
    started = time.monotonic()
    p = _plan(tools, CONTENT)
    found = [(t, snapshot.find(t, *_top(t, p))) for t in tools]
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
    up = commands.add_parser(
        "up", help="start the seed's tools with the company's structure and content"
    )
    up.add_argument("connector", nargs="*", help=f"any of {', '.join(TOOLS)}; all by default")
    up.add_argument(
        "--stage",
        choices=(STRUCTURE, CONTENT),
        default=CONTENT,
        help="stop after the structure, or write the content too (the default)",
    )
    for name, text in (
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
                return _up(_tools(args.connector), args.stage)
            case "verify":
                return _verify(_tools(args.connector))
            case "snapshot":
                return _snapshot(_tools(args.connector))
            case "restore":
                return _restore(_tools(args.connector))
            case "down":
                stack.compose("down", "--volumes", "--remove-orphans")
                for tool in TOOLS.values():
                    snapshot.mark(tool, None)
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
