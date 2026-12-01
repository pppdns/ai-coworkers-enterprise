"""``python -m coworkers_devseed <command>``; ``scripts/seed`` wraps it.

``check`` and ``teams`` read only the seed's files. The others work on the seed's tools in the
shared ``coworkers-dev`` stack (``dev/compose.yaml``, included by ``docker-compose.yml``), and
never start or remove the platform's services.
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from coworkers_devseed import admins, content, snapshot, stack, structure, teamfile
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
    if seed_dir == SEED_DIR and (why := teamfile.stale(seed_dir)):  # the platform's team file
        out.write(f"{why}\n")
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
                built = WRITERS[t.connector].build(c, s.for_tool(t.kind))
                cd[t.connector] = snapshot.fingerprint(t, CONTENT, data + b"\0" + built)
    return _Plan(s, data, c, sd, cd)


def _up(tools: list[Tool], stage: str) -> int:
    """Start the tools with the company's structure and, at the content stage, its content.

    Structure (R6): a tool without volumes (or whose restore was cut short) is restored from its
    snapshot when one matches; any other is set up and seeded, changing only what differs from
    the files, and a snapshot is saved where none matches.

    Content (R7): never reconciled. A tool already holding this content stays; else its content
    snapshot is restored; else it's put back to the bare structure (its snapshot, or empty
    volumes seeded again), the content is written and a content snapshot saved. A tool with
    content is seeded only on its bare structure, also with ``--stage structure``
    (``snapshot.decide``)."""
    started = time.monotonic()
    p = _plan(tools, stage)
    steps: dict[str, snapshot.Step] = {}
    for tool in tools:
        name = tool.connector
        cdig = p.content_digest.get(name)
        found = {STRUCTURE: snapshot.find(tool, STRUCTURE, p.structure_digest[name])}
        if cdig is not None:
            found[CONTENT] = snapshot.find(tool, CONTENT, cdig)
        volumes = stack.has_volumes(tool)
        step = snapshot.decide(
            writer=name in WRITERS,
            stage=stage,
            empty=not volumes or snapshot.interrupted(tool),
            volumes=volumes,
            held=snapshot.state(tool),
            structure=p.structure_digest[name],
            content=cdig,
            snapshots=frozenset(k for k, v in found.items() if v is not None),
        )
        if step.remove:
            stack.remove(tool)
            snapshot.forget(tool)
        if step.load is not None and (snap := found[step.load]) is not None:
            snapshot.load(tool, snap)
        steps[name] = step
    stack.up([x for t in tools for x in t.services])
    for tool in tools:
        name, step = tool.connector, steps[tool.connector]
        if step.load is not None and not admins.ready(tool):
            raise stack.StackError(f"{name}: restored, but the admin can't sign in")
        what = [step.note] if step.note else []
        if step.seed:
            what.append(_seed_structure(tool, p))
        if step.write and p.content is not None:
            snapshot.mark(tool, None)  # neither bare nor written until the snapshot is saved
            what.append(WRITERS[name].write(p.content, p.s.for_tool(tool.kind)))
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
    SEEDERS[tool.connector].seed(p.s.for_tool(tool.kind), changes)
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
        seeder, s = SEEDERS[tool.connector], p.s.for_tool(tool.kind)  # as the tool knows people
        seeder.seed(s, changes)
        diff, probes = list(changes.diff), seeder.probe(s)
        if tool.connector in WRITERS and p.content is not None:
            more, content_probes = WRITERS[tool.connector].verify(p.content, s)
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


def _snapshot(tools: list[Tool]) -> int:
    """Save each tool under the stage its volumes hold now, which must be a current one."""
    p = _plan(tools, CONTENT)
    for tool in tools:
        if not admins.ready(tool):
            raise stack.StackError(f"{tool.connector} isn't set up; run `scripts/seed up` first")
        held = snapshot.state(tool) if stack.has_volumes(tool) else None
        current = {f"{STRUCTURE}:{p.structure_digest[tool.connector]}"}
        if tool.connector in p.content_digest:
            current.add(f"{CONTENT}:{p.content_digest[tool.connector]}")
        if tool.connector not in WRITERS:
            held = f"{STRUCTURE}:{p.structure_digest[tool.connector]}"  # reconciled in place (R6)
        if held not in current:
            raise stack.StackError(
                f"{tool.connector}: its volumes don't hold the current structure or content "
                f"({held or 'unknown'}); run `scripts/seed up {tool.connector}` instead"
            )
        stage, digest = held.split(":", 1)
        path = snapshot.save(tool, stage, digest)
        say(f"{tool.connector}: saved {path}")
    return 0


def _restore(tools: list[Tool]) -> int:
    """Each tool's content snapshot, or its structure snapshot when it has no content."""
    started = time.monotonic()
    p = _plan(tools, CONTENT)
    found = []
    for t in tools:
        snap, stage = None, STRUCTURE
        if t.connector in p.content_digest:
            snap = snapshot.find(t, CONTENT, p.content_digest[t.connector])
            stage = CONTENT if snap is not None else STRUCTURE
        if snap is None:
            snap = snapshot.find(t, STRUCTURE, p.structure_digest[t.connector])
        found.append((t, snap, stage))
    if missing := [t.connector for t, snap, _ in found if snap is None]:
        raise stack.StackError(f"no snapshot for the current inputs of: {', '.join(missing)}")
    for tool, snap, _ in found:
        if snap is not None:
            snapshot.load(tool, snap)
    stack.up([x for t in tools for x in t.services])
    for tool, _, stage in found:
        if stage == STRUCTURE and tool.connector in p.content_digest:
            say(f"{tool.connector}: no content snapshot for the current inputs, so it holds the "
                f"structure only; `scripts/seed up {tool.connector}` writes its content")  # fmt: skip
        else:
            say(f"{tool.connector}: restored its {stage} snapshot")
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
    commands.add_parser("teams", help=f"write the platform's team file, {teamfile.TEAM_FILE}")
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
            case "teams":
                teamfile.TEAM_FILE.write_text(teamfile.render(SEED_DIR))
                say(f"wrote {teamfile.TEAM_FILE}")
                return 0
            case "down":
                for tool in TOOLS.values():
                    stack.remove(tool)
                    snapshot.forget(tool)
                say(
                    f"removed the seed's tools and volumes; snapshots stay in {snapshot.cache_root()}"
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
