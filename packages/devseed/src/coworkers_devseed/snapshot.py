"""Snapshots of a seeded tool's volumes (R6b, D35), so a reset takes seconds.

One snapshot per connector and stage, in a machine-wide cache shared by every worktree
(``~/.cache/coworkers/seed/<connector>-<stage>-<hash>/``), never in the repo. The hash covers
what the stage depends on: the tool's Compose services as Compose resolves them, the devseed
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
from datetime import UTC, datetime
from pathlib import Path

from coworkers_devseed import stack
from coworkers_devseed.stack import Tool

# Runs tar against the volumes; the stack already pulls it for its databases.
HELPER_IMAGE = "postgres:16-alpine"
PARTIAL = ".partial"  # a snapshot folder still being written
KEEP = 3  # snapshots kept per connector and stage
PACKAGE = Path(__file__).parent
# Each stage's own code, besides the tool's services; `{connector}` is the tool's. R7 adds a
# content stage on top of the structure.
STAGE_CODE: dict[str, tuple[str, ...]] = {
    "structure": (
        "stack.py", "admins.py", "redmine_setup.rb", "seeders/base.py", "seeders/{connector}.py",
    ),
}  # fmt: skip


def cache_root() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "coworkers" / "seed"


def fingerprint(tool: Tool, stage: str, data: bytes = b"") -> str:
    """The hash of everything the stage's result depends on: the tool's services, the stage's
    code, and ``data``, what it writes (for the structure, ``Structure.canonical``)."""
    h = hashlib.sha256()
    h.update(stack.compose("config", *tool.services).encode())
    for name in STAGE_CODE[stage]:
        name = name.format(connector=tool.connector)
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
    stack.compose("rm", "--stop", "--force", *tool.services)
    stack.compose("create", *tool.services)  # the volumes, with Compose's labels
    for vol in tool.volumes:
        _docker(
            "run", "--rm", "-v", f"{stack.volume(vol)}:/v", "-v", f"{path}:/in:ro", HELPER_IMAGE,
            "sh", "-c", f"find /v -mindepth 1 -delete && tar -C /v --numeric-owner -xzpf /in/{vol}.tar.gz",
        )  # fmt: skip
    marker.unlink()
