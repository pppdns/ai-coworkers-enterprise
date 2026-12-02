"""Redmine (connector ``redmine``, type tickets): people, a group per team, projects, members.

The roles come from the setup script (``redmine_setup.rb``), since Redmine has no API for them:
the owner team's group is Developer (sees private tickets), a restricted project's other
audience is Reporter, and an assignee from outside the owner team is Assignee (sees only its
own private tickets). A public project needs no members to be read: Redmine's non-member role
lets every signed-in person view and file there; sign-in is required, so nobody else can.
"""

from __future__ import annotations

from collections.abc import Iterator
from importlib import resources
from typing import Any

import httpx

from coworkers_devseed.seeders.base import Changes, Probe, check
from coworkers_devseed.stack import (
    ADMIN_LOGIN,
    ADMIN_NAME,
    ADMIN_PASSWORD,
    TOOLS,
    USER_PASSWORD,
    StackError,
    Tool,
    exec_in,
)
from coworkers_devseed.structure import Structure

ACTIVE, LOCKED = 1, 3
TRACKERS = ("Bug", "Feature", "Task", "Support", "Request")


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=TOOLS["redmine"].url, auth=(ADMIN_LOGIN, ADMIN_PASSWORD), timeout=60
    )


def _pages(http: httpx.Client, path: str, key: str, **params: Any) -> Iterator[dict[str, Any]]:
    offset = 0
    while True:
        body = check(http.get(path, params={**params, "limit": 100, "offset": offset}), path).json()
        yield from body[key]
        offset += len(body[key])
        if not body[key] or offset >= body.get("total_count", 0):
            return


def _ids(http: httpx.Client, path: str, key: str, names: tuple[str, ...]) -> dict[str, int]:
    found = {x["name"]: x["id"] for x in check(http.get(path), path).json()[key]}
    if missing := [n for n in names if n not in found]:
        raise StackError(
            f"redmine has no {key} {', '.join(missing)}; run `scripts/seed up redmine`"
        )
    return {n: found[n] for n in names}


def seed(s: Structure, changes: Changes) -> None:
    with _client() as http:
        roles = _ids(http, "/roles.json", "roles", ("Developer", "Reporter", "Assignee"))
        trackers = list(_ids(http, "/trackers.json", "trackers", TRACKERS).values())
        users = _people(http, s, changes)
        groups = _groups(http, s, changes, users)
        _projects(http, s, changes, users, groups, roles, trackers)


def _people(http: httpx.Client, s: Structure, changes: Changes) -> dict[str, int]:
    """login → user ID, for everyone with an account; locked if they left."""
    have = {u["login"]: u for u in _pages(http, "/users.json", "users", status="*")}
    ids: dict[str, int] = {}
    for p in s.accounts("tickets"):
        want = {"firstname": p.first, "lastname": p.last, "mail": p.email,
                "status": ACTIVE if p.active else LOCKED}  # fmt: skip
        user = have.get(p.login)
        if user is None:
            if not changes.create("user", p.login):
                continue
            body = {
                "login": p.login,
                "password": USER_PASSWORD,
                "must_change_passwd": False,
                **want,
            }
            user = check(http.post("/users.json", json={"user": body}), f"create {p.login}").json()
            user = user["user"]
            if not p.active:  # Redmine makes users active; lock in a second call
                check(
                    http.put(f"/users/{user['id']}.json", json={"user": {"status": LOCKED}}),
                    p.login,
                )
        else:
            current = {k: user.get(k) for k in want}
            if current == want:
                changes.ok("user")
            elif changes.change("user", f"{p.login}: {current} → {want}"):
                check(http.put(f"/users/{user['id']}.json", json={"user": want}), f"edit {p.login}")
        ids[p.login] = user["id"]
    return ids


def _groups(http: httpx.Client, s: Structure, changes: Changes, users: dict[str, int]) -> dict[str, int]:  # fmt: skip
    """team key → group ID; each group holds the team's current members. Members who aren't
    the seed's people, such as the platform's bots (D40), aren't the seed's to change."""
    have = {g["name"]: g["id"] for g in check(http.get("/groups.json"), "groups").json()["groups"]}
    ids: dict[str, int] = {}
    for t in s.teams:
        want = sorted(users[m] for m in t.members if m in users)
        gid = have.get(t.key)
        if gid is None:
            if changes.create("group", t.key):
                body = {"group": {"name": t.key, "user_ids": want}}
                gid = check(http.post("/groups.json", json=body), f"create group {t.key}").json()
                ids[t.key] = gid["group"]["id"]
            continue
        group = check(http.get(f"/groups/{gid}.json", params={"include": "users"}), t.key).json()
        everyone = {u["id"] for u in group["group"].get("users", [])}
        people = set(users.values())
        current = sorted(everyone & people)
        if current == want:
            changes.ok("group")
        elif changes.change("group", f"{t.key}: members {current} → {want}"):
            keep = sorted(set(want) | (everyone - people))
            check(http.put(f"/groups/{gid}.json", json={"group": {"user_ids": keep}}), t.key)
        ids[t.key] = gid
    return ids


def _projects(
    http: httpx.Client,
    s: Structure,
    changes: Changes,
    users: dict[str, int],
    groups: dict[str, int],
    roles: dict[str, int],
    trackers: list[int],
) -> None:
    for p in s.projects:
        want = {"name": p.name, "is_public": not p.private}
        resp = http.get(f"/projects/{p.key}.json", params={"include": "trackers,enabled_modules"})
        if resp.status_code == 404:
            if not changes.create("project", p.key):
                continue
            body = {"identifier": p.key, "tracker_ids": trackers,
                    "enabled_module_names": ["issue_tracking"], **want}  # fmt: skip
            check(http.post("/projects.json", json={"project": body}), f"create project {p.key}")
        else:
            project = check(resp, p.key).json()["project"]
            current = {"name": project["name"], "is_public": project["is_public"]}
            have_trackers = sorted(t["id"] for t in project.get("trackers", []))
            modules = [m["name"] for m in project.get("enabled_modules", [])]
            if (current, have_trackers, modules) == (want, sorted(trackers), ["issue_tracking"]):
                changes.ok("project")
            elif changes.change("project", f"{p.key}: {current} → {want}"):
                body = {**want, "tracker_ids": trackers, "enabled_module_names": ["issue_tracking"]}
                check(http.put(f"/projects/{p.key}.json", json={"project": body}), p.key)
        # Members: principal ID (a group or a user) → its role on this project.
        want_members: dict[int, int] = {}
        for team in {p.owner} | set(p.reporter_teams):
            if team in groups:
                want_members[groups[team]] = roles["Developer" if team == p.owner else "Reporter"]
        for login in p.reporters:
            if login in users:
                want_members[users[login]] = roles["Reporter"]
        for login in p.assignees:
            if login in users:
                want_members[users[login]] = roles["Assignee"]
        names = {i: f"group {k}" for k, i in groups.items()} | {i: k for k, i in users.items()}
        _members(http, changes, p.key, want_members, names)


def _members(
    http: httpx.Client, changes: Changes, project: str, want: dict[int, int], names: dict[int, str]
) -> None:
    """Give each principal exactly its own role here; drop the others' own roles. Roles a user
    inherits from a group are Redmine's and aren't touched; a user who has only those is still
    a member, so a role of their own is added to that membership, not a second one."""
    path = f"/projects/{project}/memberships.json"
    have: dict[int, tuple[int, list[int]]] = {}  # principal → (membership ID, its own role IDs)
    inherits: set[int] = set()  # principals that also hold roles through a group
    for m in _pages(http, path, "memberships"):
        principal = (m.get("user") or m["group"])["id"]
        have[principal] = (m["id"], [r["id"] for r in m["roles"] if not r.get("inherited")])
        if any(r.get("inherited") for r in m["roles"]):
            inherits.add(principal)
    for principal, role in sorted(want.items()):
        if principal not in have:
            if changes.create("membership", f"{project}: {names.get(principal, principal)}"):
                body = {"membership": {"user_id": principal, "role_ids": [role]}}
                check(http.post(path, json=body), f"add {principal} to {project}")
        elif have[principal][1] != [role]:
            if changes.change(
                "membership", f"{project}: {names.get(principal, principal)} role → {role}"
            ):
                body = {"membership": {"role_ids": [role]}}
                check(http.put(f"/memberships/{have[principal][0]}.json", json=body), project)
        else:
            changes.ok("membership")
    for principal, (mid, own) in sorted(have.items()):
        if (
            principal not in want
            and own
            and changes.change("membership", f"{project}: remove {names.get(principal, principal)}")
        ):
            if principal in inherits:  # keep the group's roles; drop only its own
                body = {"membership": {"role_ids": []}}
                check(http.put(f"/memberships/{mid}.json", json=body), f"drop {principal}'s role")
            else:
                check(http.delete(f"/memberships/{mid}.json"), f"remove {principal} from {project}")


def probe(s: Structure) -> list[Probe]:
    """For each project, an owner-team member and someone outside it, asking as them."""
    out = []
    teams = {t.key: t.members for t in s.teams}
    accounts = [p.login for p in s.accounts("tickets") if p.active]
    with _client() as http:
        for p in s.projects:
            inside = set(teams.get(p.owner, ())) | {
                m for t in p.reporter_teams for m in teams.get(t, ())
            } | set(p.reporters) | set(p.assignees)  # fmt: skip
            who_in = min(inside) if inside else None
            who_out = next((login for login in accounts if login not in inside), None)
            for who, expect in ((who_in, True), (who_out, not p.private)):
                if who is None:
                    continue
                resp = http.get(f"/projects/{p.key}.json", headers={"X-Redmine-Switch-User": who})
                out.append(Probe(f"project {p.key}", who, expect, resp.status_code == 200))
    return out


# The first admin (R6b). The setup script also turns on the REST API, loads the default data and
# adds the trackers beyond it, so it reruns on a fresh structure.
SETUP_RERUNS = True
# Redmine's trackers beyond its default data (Bug, Feature, Support): the seed's `tracker`s.
EXTRA_TRACKERS = ("Task", "Request")


def admin_ready(tool: Tool) -> bool:
    with httpx.Client(base_url=tool.url, timeout=30) as http:
        resp = http.get("/users/current.json", auth=(ADMIN_LOGIN, ADMIN_PASSWORD))
        return resp.status_code == 200


def ensure_admin(tool: Tool, email: str) -> None:
    first, last = ADMIN_NAME.split(" ", 1)
    script = resources.files("coworkers_devseed").joinpath("redmine_setup.rb").read_text()
    env = {
        "SEED_ADMIN_LOGIN": ADMIN_LOGIN,
        "SEED_ADMIN_PASSWORD": ADMIN_PASSWORD,
        "SEED_ADMIN_FIRSTNAME": first,
        "SEED_ADMIN_LASTNAME": last,
        "SEED_ADMIN_MAIL": email,
        "SEED_TRACKERS": " ".join(EXTRA_TRACKERS),
    }
    exec_in(tool.app, "bundle", "exec", "rails", "runner", "-", env=env, input=script)
