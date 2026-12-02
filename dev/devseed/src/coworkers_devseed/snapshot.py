"""Snapshots of a seeded tool's volumes (R6b, D35), so a reset takes seconds.

One snapshot per connector and stage, in a machine-wide cache shared by every worktree
(``~/.cache/coworkers/seed/<connector>-<stage>-<hash>/``), never in the repo. The hash covers
what the stage depends on: the tool's Compose services as Compose resolves them (from
``dev/compose.yaml`` alone, so the platform's settings don't change it), the devseed
code that sets it up, and the seed files it reads. A changed input gives a new hash, so a stale
snapshot is never restored; saving one keeps that connector's newest few of the stage.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from coworkers_devseed import stack
from coworkers_devseed.content import TOOL_OF_TYPE
from coworkers_devseed.stack import Tool

# Runs tar against the volumes; the stack already pulls it for its databases.
HELPER_IMAGE = "postgres:16-alpine"
PARTIAL = ".partial"  # a snapshot folder still being written
KEEP = 3  # snapshots kept per connector and stage
PACKAGE = Path(__file__).parent
STRUCTURE, CONTENT = "structure", "content"
# Each stage's own code, besides the tool's services and its entry in ``stack.TOOLS``;
# `{connector}` is the tool's. The content stage (R7) is written on top of the structure, so its
# hash covers the structure's code too. Only shared code and the tool's own modules count, so
# adding another tool (R13) changes no other tool's snapshots.
_STRUCTURE_CODE = ("admins.py", "seeders/base.py", "seeders/{connector}.py")
STAGE_CODE: dict[str, tuple[str, ...]] = {
    STRUCTURE: _STRUCTURE_CODE,
    CONTENT: (*_STRUCTURE_CODE, "content.py", "writers/{connector}.py"),
}


def stage_files(tool: Tool, stage: str) -> list[str]:
    """The package's files the stage's result depends on, for ``tool``."""
    own = tool.setup_files + (tool.content_files if stage == CONTENT else ())
    return [name.format(connector=tool.connector) for name in STAGE_CODE[stage]] + list(own)


def content_links() -> list[tuple[str, str, stack.Links]]:
    """Each type's primary tool, its URL and link shapes: what rendered content links to."""
    return [(n, stack.TOOLS[n].url, stack.TOOLS[n].links) for n in sorted(TOOL_OF_TYPE.values())]


def cache_root() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "coworkers" / "seed"


def fingerprint(tool: Tool, stage: str, data: bytes = b"") -> str:
    """The hash of everything the stage's result depends on: the tool's services, the stage's
    code, and ``data``, what it writes (for the structure, ``Structure.canonical``)."""
    h = hashlib.sha256()
    h.update(stack.services_config(tool.services).encode())
    h.update(b"\0" + tool.describe())
    if stage == CONTENT:  # its links to other types' objects take their primary tools' shapes
        h.update(b"\0" + repr(content_links()).encode())
    for name in stage_files(tool, stage):
        h.update(name.encode() + b"\0" + (PACKAGE / name).read_bytes())
    h.update(b"\0" + data)
    return h.hexdigest()[:16]


def _dir(tool: Tool, stage: str, digest: str) -> Path:
    return cache_root() / f"{tool.connector}-{stage}-{digest}"


def find(tool: Tool, stage: str, digest: str) -> Path | None:
    path = _dir(tool, stage, digest)
    return path if (path / "manifest.json").exists() else None


def _docker(*args: str) -> None:
    cmd = ["docker", *args]
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603 - ours
    if done.returncode != 0:
        raise stack.StackError(f"`docker {' '.join(args)}` failed: {done.stderr.strip()[-2000:]}")


def save(tool: Tool, stage: str, digest: str) -> Path:
    """Stop the tool, tar its volumes into the cache, start it again; the snapshot's folder."""
    final = _dir(tool, stage, digest)
    work = final.with_name(f"{final.name}.{os.getpid()}{PARTIAL}")
    work.mkdir(parents=True)
    stack.compose("stop", *tool.services)
    try:
        for vol in tool.volumes:
            _docker(
                "run", "--rm", "-v", f"{stack.volume(vol)}:/v:ro", "-v", f"{work}:/out",
                HELPER_IMAGE, "tar", "-C", "/v", "--numeric-owner", "-czf", f"/out/{vol}.tar.gz", ".",
            )  # fmt: skip
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        try:
            stack.up(tool.services)
        except stack.StackError as e:
            sys.stderr.write(f"also couldn't start {tool.connector} again: {e}\n")
        raise
    stack.up(tool.services)
    manifest = {
        "connector": tool.connector,
        "stage": stage,
        "hash": digest,
        "volumes": list(tool.volumes),
        "saved_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    shutil.rmtree(final, ignore_errors=True)
    work.rename(final)
    mark(tool, f"{stage}:{digest}")
    # Keep the newest few, so worktrees on different setup code don't delete each other's.
    others = [
        p
        for p in cache_root().glob(f"{tool.connector}-{stage}-*")
        if p != final and not p.name.endswith(PARTIAL)
    ]
    others.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for old in others[KEEP - 1 :]:
        shutil.rmtree(old, ignore_errors=True)
    return final


def _state(tool: Tool) -> Path:
    return cache_root() / f".state-{stack.PROJECT}-{tool.connector}"


def state(tool: Tool) -> str | None:
    """What the tool's volumes hold, as ``<stage>:<hash>``, when a snapshot was saved or loaded
    since they were made; None when unknown. Content is rebuilt on the bare structure, so the
    content stage needs to know whether the volumes hold anything else (R7)."""
    path = _state(tool)
    if not path.exists():
        return None
    value, _, made = path.read_text().strip().partition(" ")
    # volumes removed (or made again by hand) hold nothing the marker says
    now = stack.created(tool)
    return value or None if now and made == now else None


def mark(tool: Tool, value: str | None) -> None:
    """Record what the tool's volumes hold (None: unknown)."""
    path = _state(tool)
    if value is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{value} {stack.created(tool)}\n")


def forget(tool: Tool) -> None:
    """Drop both markers, for volumes that were removed."""
    mark(tool, None)
    _loading(tool).unlink(missing_ok=True)


@dataclass(frozen=True)
class Step:
    """What ``scripts/seed up`` does with one tool, in order."""

    load: str | None = None  # the stage whose snapshot replaces the volumes first
    remove: bool = False  # empty the volumes first
    seed: bool = False  # seed the structure (set up from scratch when no snapshot matches)
    write: bool = False  # write the content and save its snapshot
    note: str = ""  # what was done, when nothing else is


def decide(
    *,
    writer: bool,
    stage: str,
    empty: bool,
    volumes: bool,
    held: str | None,
    structure: str,
    content: str | None,
    snapshots: frozenset[str],
) -> Step:
    """What to do with a tool. ``writer``: it has content (R7); ``stage``: how far ``up`` goes;
    ``empty``: no volumes, or a load into them was cut short; ``volumes``: they exist; ``held``:
    its state marker; ``structure``/``content``: the hashes of its stages now; ``snapshots``:
    which of the two stages have a snapshot for those hashes.

    Content is never reconciled (R7), so a tool with a writer is seeded or written only on its
    bare structure; anything else in its volumes is replaced. A tool without one is reconciled
    in place, as in R6."""
    bare = f"{STRUCTURE}:{structure}"
    if not writer:
        if empty and STRUCTURE in snapshots:
            return Step(load=STRUCTURE, note="restored its structure snapshot")
        return Step(remove=empty and volumes, seed=True)
    write = stage == CONTENT
    if write and not empty and held == f"{CONTENT}:{content}":
        return Step(note="content up to date")
    if write and CONTENT in snapshots:
        return Step(load=CONTENT, note="restored its content snapshot")
    if not empty and held == bare:
        return Step(seed=True, write=write)
    if STRUCTURE in snapshots:
        return Step(load=STRUCTURE, write=write, note="restored its structure snapshot")
    return Step(remove=volumes, seed=True, write=write)


def _loading(tool: Tool) -> Path:
    return cache_root() / f".loading-{stack.PROJECT}-{tool.connector}"


def interrupted(tool: Tool) -> bool:
    """Whether a load into the tool's volumes started and never finished."""
    return _loading(tool).exists()


def load(tool: Tool, path: Path) -> None:
    """Replace the tool's volumes with the snapshot's, leaving it stopped; start it with
    ``stack.up``, so several tools warm up at once. A marker stays while it runs, so a load
    that's cut short is redone (``interrupted``) instead of passing for a set-up tool."""
    marker = _loading(tool)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()
    mark(tool, None)
    stack.compose("rm", "--stop", "--force", *tool.services)
    stack.compose("create", *tool.services)  # the volumes, with Compose's labels
    for vol in tool.volumes:
        _docker(
            "run", "--rm", "-v", f"{stack.volume(vol)}:/v", "-v", f"{path}:/in:ro", HELPER_IMAGE,
            "sh", "-c", f"find /v -mindepth 1 -delete && tar -C /v --numeric-owner -xzpf /in/{vol}.tar.gz",
        )  # fmt: skip
    marker.unlink()
    manifest = json.loads((path / "manifest.json").read_text())
    mark(tool, f"{manifest['stage']}:{manifest['hash']}")
