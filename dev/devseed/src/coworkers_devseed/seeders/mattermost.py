"""Mattermost (connector ``mattermost``, type chat): people, the team, channels and members.

One invite-only team, the company's key. People get their title as position and their time
zone; people who left are deactivated. Public channels are open (``O``), restricted ones private
(``P``); members are reconciled both ways. The seed's admin creates the channels and is taken out of
each again (it reads them as an admin), except Town Square, which every team member is in and
nobody can leave. Bots are left where they are in the team and public channels: they're the
platform's (its agents' and its reader's, R8), which the platform adds itself; a restricted
channel keeps exactly its audience and the bots ``places.yaml`` names for it (``bots``, R15b).
The team's default Off-Topic channel isn't one of the company's places, so it's archived.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import httpx

from coworkers_devseed.seeders.base import Changes, Probe, check
from coworkers_devseed.stack import (
    ADMIN_LOGIN,
    ADMIN_PASSWORD,
    TOOLS,
    USER_PASSWORD,
    StackError,
    Tool,
    exec_in,
)
from coworkers_devseed.structure import Structure

DEFAULT_CHANNEL = "town-square"


def _login(username: str, password: str) -> httpx.Client:
    http = httpx.Client(base_url=f"{TOOLS['mattermost'].url}/api/v4", timeout=60)
    resp = http.post("/users/login", json={"login_id": username, "password": password})
    if resp.status_code != 200:
        http.close()
        raise StackError(f"mattermost refused {username}'s sign-in: HTTP {resp.status_code}")
    http.headers["Authorization"] = f"Bearer {resp.headers['Token']}"
    return http


def _pages(http: httpx.Client, path: str, **params: Any) -> Iterator[dict[str, Any]]:
    page = 0
    while True:  # httpx replaces a path's own query with params, so extra ones go here
        items = check(http.get(path, params=params | {"page": page, "per_page": 200}), path).json()
        yield from items
        if len(items) < 200:
            return
        page += 1


def seed(s: Structure, changes: Changes) -> None:
    http = _login(ADMIN_LOGIN, ADMIN_PASSWORD)
    try:
        me = check(http.get("/users/me"), "me").json()["id"]
        # The platform's, disabled ones too (a re-enabled bot isn't added back, H3): never removed.
        bots = {b["user_id"]: b["username"] for b in _pages(http, "/bots", include_deleted="true")}
        users = _people(http, s, changes)
        team = _team(http, s, changes, users, me, set(bots))
        if team is not None:
            _channels(http, s, changes, team, users, me, bots)
    finally:
        http.post("/users/logout")
        http.close()


def _people(http: httpx.Client, s: Structure, changes: Changes) -> dict[str, str]:
    """login → user ID for everyone with an account; people who left deactivated."""
    accounts = s.accounts("chat")
    found = check(http.post("/users/usernames", json=[p.login for p in accounts]), "users").json()
    have = {u["username"]: u for u in found}
    ids: dict[str, str] = {}
    for p in accounts:
        tz = {"useAutomaticTimezone": "false", "manualTimezone": p.tz, "automaticTimezone": ""}
        want = {"first_name": p.first, "last_name": p.last, "position": p.title, "email": p.email}
        user = have.get(p.login)
        if user is None:
            if not changes.create("user", p.login):
                continue
            body = {"username": p.login, "password": USER_PASSWORD, **want}
            user = check(http.post("/users", json=body), f"create {p.login}").json()
            check(http.put(f"/users/{user['id']}/patch", json={"timezone": tz}), p.login)
            user["timezone"] = tz
        current = {k: user.get(k) for k in want}
        if current != want or user.get("timezone", {}).get("manualTimezone") != p.tz:
            if changes.change("user", f"{p.login}: {current} → {want}"):
                body = {**want, "timezone": tz}
                check(http.put(f"/users/{user['id']}/patch", json=body), f"edit {p.login}")
        elif user["username"] in have:
            changes.ok("user")
        active = not user.get("delete_at")
        if active != p.active and changes.change("user", f"{p.login}: active → {p.active}"):
            check(http.put(f"/users/{user['id']}/active", json={"active": p.active}), p.login)
        ids[p.login] = user["id"]
    return ids


def _team(
    http: httpx.Client, s: Structure, changes: Changes, users: dict[str, str], me: str,
    bots: set[str],
) -> str | None:  # fmt: skip
    resp = http.get(f"/teams/name/{s.org}")
    if resp.status_code == 404:
        if not changes.create("team", s.org):
            return None
        body = {"name": s.org, "display_name": s.company, "type": "I"}
        team = check(http.post("/teams", json=body), f"create team {s.org}").json()
    else:
        team = check(resp, f"team {s.org}").json()
        changes.ok("team")
    active = {users[p.login] for p in s.accounts("chat") if p.active and p.login in users}
    have = {
        m["user_id"] for m in _pages(http, f"/teams/{team['id']}/members") if not m.get("delete_at")
    }
    names = {uid: login for login, uid in users.items()}
    for uid in sorted(active - have):
        if changes.create("team member", names.get(uid, uid)):
            body = {"team_id": team["id"], "user_id": uid}
            check(http.post(f"/teams/{team['id']}/members", json=body), "add to team")
    for uid in sorted(have - active - {me} - bots):  # someone who left, or not a seed person
        if changes.change("team member", f"remove {names.get(uid, uid)}"):
            check(http.delete(f"/teams/{team['id']}/members/{uid}"), "remove from team")
    changes.same["team member"] += len(active & have)
    return team["id"]


def _channels(
    http: httpx.Client, s: Structure, changes: Changes, team: str, users: dict[str, str], me: str,
    bots: dict[str, str],
) -> None:  # fmt: skip
    names = {uid: login for login, uid in users.items()}
    for c in s.channels:
        kind = "P" if c.private else "O"
        resp = http.get(f"/teams/{team}/channels/name/{c.key}", params={"include_deleted": "true"})
        if resp.status_code == 404:
            if not changes.create("channel", c.key):
                continue
            body = {"team_id": team, "name": c.key, "display_name": c.name, "purpose": c.purpose,
                    "type": kind}  # fmt: skip
            channel = check(http.post("/channels", json=body), f"create channel {c.key}").json()
        else:
            channel = check(resp, c.key).json()
            if channel.get("delete_at") and changes.change("channel", f"{c.key}: restore"):
                check(http.post(f"/channels/{channel['id']}/restore"), f"restore {c.key}")
            want = {"display_name": c.name, "purpose": c.purpose}
            current = {k: channel.get(k) for k in want}
            if channel["type"] != kind and changes.change("channel", f"{c.key}: type → {kind}"):
                check(http.put(f"/channels/{channel['id']}/privacy", json={"privacy": kind}), c.key)
            if current != want:
                if changes.change("channel", f"{c.key}: {current} → {want}"):
                    check(http.put(f"/channels/{channel['id']}/patch", json=want), c.key)
            elif channel["type"] == kind:
                changes.ok("channel")
        # A restricted channel keeps exactly its audience and the bots the seed names for it.
        spared = {uid for uid, name in bots.items() if not c.private or name in c.bots}
        _members(http, changes, c.key, channel["id"], {users[m] for m in c.members if m in users}, me, names, spared)  # fmt: skip
    resp = http.get(f"/teams/{team}/channels/name/off-topic")
    if resp.status_code == 200 and changes.change("channel", "off-topic: archive"):
        check(http.delete(f"/channels/{resp.json()['id']}"), "archive off-topic")


def _members(
    http: httpx.Client,
    changes: Changes,
    key: str,
    channel: str,
    want: set[str],
    me: str,
    names: dict[str, str],
    bots: set[str],
) -> None:
    have: set[str] = {m["user_id"] for m in _pages(http, f"/channels/{channel}/members")} - bots
    if key == DEFAULT_CHANNEL:
        have -= {me}  # the admin, a team member, can't leave it either
    for uid in sorted(want - have):
        if changes.create("channel member", f"{key}: {names.get(uid, uid)}"):
            check(http.post(f"/channels/{channel}/members", json={"user_id": uid}), key)
    if key != DEFAULT_CHANNEL:  # nobody can leave Town Square
        for uid in sorted(have - want):
            if changes.change("channel member", f"{key}: remove {names.get(uid, uid)}"):
                check(http.delete(f"/channels/{channel}/members/{uid}"), key)
    changes.same["channel member"] += len(want & have)


def probe(s: Structure) -> list[Probe]:
    """For each private channel, a member and someone outside it, signed in as them."""
    out = []
    accounts = [p.login for p in s.accounts("chat") if p.active]
    for c in (c for c in s.channels if c.private):
        who_in = min(c.members) if c.members else None
        who_out = next((login for login in accounts if login not in c.members), None)
        for who, expect in ((who_in, True), (who_out, False)):
            if who is None:
                continue
            http = _login(who, USER_PASSWORD)
            try:
                resp = http.get(f"/teams/name/{s.org}/channels/name/{c.key}")
            finally:
                http.post("/users/logout")
                http.close()
            out.append(Probe(f"channel {c.key}", who, expect, resp.status_code == 200))
    return out


__all__ = ["probe", "seed"]


# The first admin (R6b): only the admin, so a working one skips it.
SETUP_RERUNS = False


def admin_ready(tool: Tool) -> bool:
    body = {"login_id": ADMIN_LOGIN, "password": ADMIN_PASSWORD}
    with httpx.Client(base_url=tool.url, timeout=30) as http:
        return http.post("/api/v4/users/login", json=body).status_code == 200


def ensure_admin(tool: Tool, email: str) -> None:
    mmctl = ("/mattermost/bin/mmctl", "--local", "user")
    try:
        exec_in(
            tool.app,
            *mmctl, "create", "--system-admin", "--email-verified",
            "--username", ADMIN_LOGIN, "--email", email, "--password", ADMIN_PASSWORD,
        )  # fmt: skip
    except StackError as e:  # the admin exists but its password was changed
        if "already exists" not in str(e) and "already taken" not in str(e):
            raise
        exec_in(tool.app, *mmctl, "change-password", ADMIN_LOGIN, "--password", ADMIN_PASSWORD)
