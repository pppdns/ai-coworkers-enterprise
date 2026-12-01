"""Mattermost's content (connector ``mattermost``, type chat; R7a): threads, replies, reactions
and direct conversations, backdated by the tool's bulk import.

``build`` makes the import file (JSON Lines) from the files alone: channel threads as posts with
their replies and reactions, direct conversations as direct posts. ``write`` copies it into the
container and runs it with ``mmctl --local import process --bypass-upload``, then waits for the
job. Every post keeps its time (``create_at``); a reaction comes a minute after its post, in
order. ``verify`` reads every place back through the API and lists what differs.

The import runs on the structure only (R7: content is rebuilt, never reconciled), so it never
meets its own posts; the tool would merge a person's posts in one place at the same millisecond,
which the seed check rules out.
"""

from __future__ import annotations

import io
import json
import subprocess
import tempfile
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx

from coworkers_devseed.content import Content, ms
from coworkers_devseed.model import Thread
from coworkers_devseed.seeders.base import Probe, check
from coworkers_devseed.seeders.mattermost import _login, _pages
from coworkers_devseed.stack import (
    ADMIN_LOGIN,
    ADMIN_PASSWORD,
    COMPOSE_FILE,
    PROJECT,
    TOOLS,
    USER_PASSWORD,
    StackError,
    exec_in,
)
from coworkers_devseed.structure import Structure

INSIDE = "/tmp/seed-content.zip"  # noqa: S108 - inside the tool's container, which nothing shares
REACTION_GAP = 60_000  # a reaction comes this many milliseconds after its post, one after another
JOB_TIMEOUT = 600  # seconds


def _urls() -> dict[str, str]:
    return {t.connector: t.url for t in TOOLS.values()}


def _text(c: Content, text: str) -> str:
    return c.render(text.strip(), "chat", _urls())


def _threads(c: Content) -> Iterator[Thread]:
    for f in c.chat:
        yield from f.threads


def _body(c: Content, t: Thread) -> dict[str, Any]:
    root, *replies = t.posts
    body: dict[str, Any] = {
        "user": root.by,
        "message": _text(c, root.text),
        "create_at": ms(c.day, root.at),
        "replies": [
            {
                "user": p.by,
                "message": _text(c, p.text),
                "create_at": ms(c.day, p.at),
                **_reactions(c, p),
            }
            for p in replies
        ],
        **_reactions(c, root),
    }
    if not body["replies"]:
        del body["replies"]
    return body


def _reactions(c: Content, post: Any) -> dict[str, Any]:
    if not post.reactions:
        return {}
    start = ms(c.day, post.at)
    return {
        "reactions": [
            {"user": r.by, "emoji_name": r.emoji, "create_at": start + REACTION_GAP * (k + 1)}
            for k, r in enumerate(post.reactions)
        ]
    }


def build(c: Content, s: Structure) -> bytes:
    """The import file: a version line, channel posts, then direct posts, as the format wants."""
    lines: list[dict[str, Any]] = [{"type": "version", "version": 1}]
    threads = sorted(_threads(c), key=lambda t: t.posts[0].at)
    for t in threads:
        if t.channel is not None:
            post = {"team": s.org, "channel": t.channel, **_body(c, t)}
            lines.append({"type": "post", "post": post})
    for t in threads:
        if t.dm is not None:
            post = {"channel_members": sorted(t.dm), **_body(c, t)}
            lines.append({"type": "direct_post", "direct_post": post})
    return "".join(json.dumps(line, sort_keys=True) + "\n" for line in lines).encode()


def write(c: Content, s: Structure) -> str:
    """Import the content; what it wrote."""
    data = build(c, s)
    if data.count(b"\n") <= 1:
        return "nothing to import"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("import.jsonl", data)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "seed-content.zip"
        path.write_bytes(buf.getvalue())
        _cp(path, INSIDE)
    out = exec_in("mattermost", "mmctl", "--local", "import", "process", "--bypass-upload",
                  INSIDE, "--json")  # fmt: skip
    job = _one(out)["id"]
    _wait(job)
    posts = sum(len(t.posts) for t in _threads(c))
    return f"imported {len(data.splitlines()) - 1} threads, {posts} posts"


def _cp(local: Path, inside: str) -> None:
    cmd = ["docker", "compose", "-p", PROJECT, "-f", str(COMPOSE_FILE), "cp", str(local),
           f"mattermost:{inside}"]  # fmt: skip
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603 - ours
    if done.returncode != 0:
        raise StackError(f"copying the import into mattermost failed: {done.stderr.strip()}")


def _one(out: str) -> dict[str, Any]:
    """The job in mmctl's JSON answer, which is a list of one."""
    parsed = json.loads(out)
    return parsed[0] if isinstance(parsed, list) else parsed


def _wait(job: str) -> None:
    deadline = time.monotonic() + JOB_TIMEOUT
    while time.monotonic() < deadline:
        out = exec_in("mattermost", "mmctl", "--local", "import", "job", "show", job, "--json")
        info = _one(out)
        status = info.get("status")
        if status == "success":
            return
        if status in ("error", "canceled", "cancel_requested"):
            raise StackError(f"mattermost's import failed: {info.get('data', {})}")
        time.sleep(2)
    raise StackError(f"mattermost's import job {job} didn't finish in {JOB_TIMEOUT} s")


# Verifying


def _expected(c: Content, t: Thread) -> list[tuple[str, int, str, list[tuple[str, str]]]]:
    """(login, create_at, message, reactions) per post, root first."""
    return [
        (p.by, ms(c.day, p.at), _text(c, p.text), sorted((r.by, r.emoji) for r in p.reactions))
        for p in t.posts
    ]


def _actual(
    http: httpx.Client, channel: str, names: dict[str, str]
) -> dict[tuple[int, str], list[tuple[str, int, str, list[tuple[str, str]]]]]:
    """The channel's user posts as threads keyed by the root's time and author: (login, create_at,
    message, reactions) per post, root first."""
    posts: dict[str, Any] = {}
    page = 0
    while True:
        params = {"page": page, "per_page": 200}
        got = check(http.get(f"/channels/{channel}/posts", params=params), "posts").json()
        posts.update(got["posts"])
        if len(got["order"]) < 200:
            break
        page += 1
    roots: dict[str, list[Any]] = {}
    for p in posts.values():
        if p.get("type") or p.get("delete_at"):
            continue  # system messages (joins, leaves) and deleted posts
        roots.setdefault(p.get("root_id") or p["id"], []).append(p)

    def one(p: Any) -> tuple[str, int, str, list[tuple[str, str]]]:
        reactions = sorted(
            (names.get(r["user_id"], r["user_id"]), r["emoji_name"])
            for r in (p.get("metadata") or {}).get("reactions") or []
        )
        return (names.get(p["user_id"], p["user_id"]), p["create_at"], p["message"], reactions)

    out = {}
    for root_id, items in roots.items():
        items.sort(key=lambda p: (p["id"] != root_id, p["create_at"]))
        posts_ = [one(p) for p in items]
        out[(posts_[0][1], posts_[0][0])] = posts_
    return out


def verify(c: Content, s: Structure) -> tuple[list[str], list[Probe]]:
    """What differs between the tool and the files, and who can read each direct conversation."""
    diffs: list[str] = []
    http = _login(ADMIN_LOGIN, ADMIN_PASSWORD)
    try:
        # by name, so deactivated people (who left) are found too
        logins = [p.login for p in s.accounts("chat")]
        found = check(http.post("/users/usernames", json=logins), "users").json()
        users = {u["username"]: u["id"] for u in found}
        names = {uid: login for login, uid in users.items()}
        team = check(http.get(f"/teams/name/{s.org}"), "team").json()["id"]
        want: dict[str, dict[tuple[int, str], Any]] = {}
        for t in _threads(c):
            place = t.channel or "dm:" + ",".join(sorted(t.dm or ()))
            root = (ms(c.day, t.posts[0].at), t.posts[0].by)
            want.setdefault(place, {})[root] = (t.key, _expected(c, t))
        places = {ch.key for ch in s.channels} | set(want)
        dms = _direct_channels(http, users, names, want)
        for place in sorted(places):
            if place.startswith("dm:"):
                channel = dms.get(place)
            else:
                resp = http.get(f"/teams/{team}/channels/name/{place}")
                channel = resp.json()["id"] if resp.status_code == 200 else None
            if channel is None:
                diffs.append(f"- {place}: no such channel")
                continue
            have = _actual(http, channel, names)
            for root, (key, posts) in want.get(place, {}).items():
                got = have.pop(root, None)
                if got is None:
                    diffs.append(f"- thread {key} in {place}: missing")
                elif got != posts:
                    diffs.append(f"~ thread {key} in {place}: {_first_difference(posts, got)}")
            for (at, _), posts in have.items():
                diffs.append(f"+ {place}: a thread nobody wrote, by {posts[0][0]} at {at}")
        probes = _probes(c, s, dms)
    finally:
        http.post("/users/logout")
        http.close()
    return diffs, probes


def _direct_channels(
    http: httpx.Client, users: dict[str, str], names: dict[str, str], want: dict[str, Any]
) -> dict[str, str]:
    """``dm:<logins>`` → channel ID, for every direct conversation in the files."""
    found: dict[str, str] = {}
    seen: set[str] = set()
    firsts = sorted({p[3:].split(",")[0] for p in want if p.startswith("dm:")})
    for login in firsts:  # each conversation is among its first member's channels
        for ch in _pages(http, f"/users/{users[login]}/channels"):
            if ch["type"] not in ("D", "G") or ch["id"] in seen:
                continue
            seen.add(ch["id"])
            members = sorted(
                names.get(m["user_id"], m["user_id"])
                for m in _pages(http, f"/channels/{ch['id']}/members")
            )
            found.setdefault("dm:" + ",".join(members), ch["id"])
    return found


def _first_difference(want: list[Any], got: list[Any]) -> str:
    if len(want) != len(got):
        return f"{len(got)} posts, the files have {len(want)}"
    for w, g in zip(want, got, strict=True):
        if w != g:
            return f"post at {w[1]}: the tool has {g!r}, the files {w!r}"
    return "differs"


def _probes(c: Content, s: Structure, dms: dict[str, str]) -> list[Probe]:
    """For the first direct conversation, a member reads it and an outsider can't."""
    first = next((t for t in _threads(c) if t.dm is not None), None)
    if first is None or first.dm is None:
        return []
    place = "dm:" + ",".join(sorted(first.dm))
    channel = dms.get(place)
    active = sorted(p.login for p in s.accounts("chat") if p.active)
    outsider = next(login for login in active if login not in first.dm)
    out = []
    for who, expect in ((min(first.dm), True), (outsider, False)):
        if channel is None:
            out.append(Probe(f"direct conversation {first.key}", who, expect, False))
            continue
        http = _login(who, USER_PASSWORD)
        try:
            saw = http.get(f"/channels/{channel}/posts").status_code == 200
        finally:
            http.post("/users/logout")
            http.close()
        out.append(Probe(f"direct conversation {first.key}", who, expect, saw))
    return out


__all__ = ["build", "verify", "write"]
