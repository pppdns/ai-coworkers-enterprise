"""Gitea (connector ``gitea``, type git): people, the organization, its teams and repos.

Repos are made empty: R7 writes their history with backdated commits. A team's key is its Gitea
team (``@<org>/<key>`` in CODEOWNERS); it writes to the repos it owns or code-owns. A restricted
repo is private, and its audience outside those teams reads it as collaborators, since a Gitea
team has one permission for all its repos.
"""

from __future__ import annotations

from collections.abc import Iterator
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

# What a team must match; `permission` isn't here: with units_map Gitea reports it as "none".
DRIFT = ("description", "units_map", "includes_all_repositories", "can_create_org_repo")
UNITS = ("repo.code", "repo.issues", "repo.pulls", "repo.releases", "repo.wiki", "repo.projects")


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=f"{TOOLS['gitea'].url}/api/v1", auth=(ADMIN_LOGIN, ADMIN_PASSWORD), timeout=60
    )


def _pages(http: httpx.Client, path: str) -> Iterator[dict[str, Any]]:
    page = 1
    while True:
        items = check(http.get(path, params={"page": page, "limit": 50}), path).json()
        yield from items
        if len(items) < 50:
            return
        page += 1


def seed(s: Structure, changes: Changes) -> None:
    with _client() as http:
        _people(http, s, changes)
        team_ids = _org_and_teams(http, s, changes)
        _repos(http, s, changes, team_ids)


def _people(http: httpx.Client, s: Structure, changes: Changes) -> None:
    for p in s.accounts("git"):
        resp = http.get(f"/users/{p.login}")
        if resp.status_code == 404:
            if changes.create("user", p.login):
                body = {
                    "username": p.login, "email": p.email, "full_name": p.name,
                    "password": USER_PASSWORD, "must_change_password": False,
                    "send_notify": False, "visibility": "limited",
                }  # fmt: skip
                check(http.post("/admin/users", json=body), f"create user {p.login}")
            else:
                continue
            resp = http.get(f"/users/{p.login}")
        user = check(resp, f"user {p.login}").json()
        want = {"full_name": p.name, "email": p.email, "prohibit_login": not p.active}
        have = {"full_name": user.get("full_name"), "email": user.get("email"),
                "prohibit_login": user.get("prohibit_login", False)}  # fmt: skip
        if have == want:
            changes.ok("user")
        elif changes.change("user", f"{p.login}: {have} → {want}"):
            body = {"login_name": p.login, "source_id": 0, **want}
            check(http.patch(f"/admin/users/{p.login}", json=body), f"edit user {p.login}")


def _org_and_teams(http: httpx.Client, s: Structure, changes: Changes) -> dict[str, int]:
    if http.get(f"/orgs/{s.org}").status_code == 404:
        if not changes.create("org", s.org):
            return {}
        body = {"username": s.org, "full_name": s.company, "visibility": "limited"}
        check(http.post("/orgs", json=body), f"create org {s.org}")
    else:
        changes.ok("org")
    teams = {t["name"]: t for t in _pages(http, f"/orgs/{s.org}/teams")}
    ids: dict[str, int] = {}
    accounts = {p.login for p in s.accounts("git")}
    for name in sorted(set(teams) - {t.key for t in s.teams} - {"Owners"}):
        # a team that's gone from the seed, or made by hand; its access goes with it
        if changes.change("team", f"{name}: delete"):
            check(http.delete(f"/teams/{teams[name]['id']}"), f"delete team {name}")
    for t in s.teams:
        body = {
            "name": t.key, "description": t.name, "permission": "write",
            "includes_all_repositories": False, "can_create_org_repo": False,
            "units": list(UNITS), "units_map": dict.fromkeys(UNITS, "write"),
        }  # fmt: skip
        team = teams.get(t.key)
        if team is None:
            if not changes.create("team", t.key):
                continue
            team = check(
                http.post(f"/orgs/{s.org}/teams", json=body), f"create team {t.key}"
            ).json()
        # With units_map, Gitea reports `permission` as "none" and keeps the access per unit.
        elif any(team.get(k) != body[k] for k in DRIFT):
            if changes.change("team", t.key):
                check(http.patch(f"/teams/{team['id']}", json=body), f"edit team {t.key}")
        else:
            changes.ok("team")
        ids[t.key] = team["id"]
        # Members who aren't the seed's people, such as the platform's bots (D40), stay.
        have = {u["login"] for u in _pages(http, f"/teams/{team['id']}/members")} & accounts
        _reconcile(
            changes, "team member", t.key, have, set(t.members) & accounts,
            add=lambda login, tid=team["id"]: http.put(f"/teams/{tid}/members/{login}"),
            remove=lambda login, tid=team["id"]: http.delete(f"/teams/{tid}/members/{login}"),
        )  # fmt: skip
    return ids


def _repos(http: httpx.Client, s: Structure, changes: Changes, team_ids: dict[str, int]) -> None:
    for r in s.repos:
        resp = http.get(f"/repos/{s.org}/{r.key}")
        if resp.status_code == 404:
            if not changes.create("repo", r.key):
                continue
            body = {"name": r.key, "description": r.description, "private": r.private,
                    "auto_init": False, "default_branch": "main"}  # fmt: skip
            check(http.post(f"/orgs/{s.org}/repos", json=body), f"create repo {r.key}")
        else:
            repo = check(resp, f"repo {r.key}").json()
            if (repo["description"], repo["private"]) != (r.description, r.private):
                if changes.change("repo", r.key):
                    body = {"description": r.description, "private": r.private}
                    check(http.patch(f"/repos/{s.org}/{r.key}", json=body), f"edit repo {r.key}")
            else:
                changes.ok("repo")
        collaborators = {u["login"] for u in _pages(http, f"/repos/{s.org}/{r.key}/collaborators")}
        for login in sorted(set(r.readers) & collaborators):  # still read-only?
            perm = http.get(f"/repos/{s.org}/{r.key}/collaborators/{login}/permission").json()
            if perm.get("permission") != "read" and changes.change(
                "collaborator", f"{r.key}: {login} → read"
            ):
                body = {"permission": "read"}
                check(http.put(f"/repos/{s.org}/{r.key}/collaborators/{login}", json=body), login)
        _reconcile(
            changes, "collaborator", r.key, collaborators - {ADMIN_LOGIN}, set(r.readers),
            add=lambda login, key=r.key: http.put(
                f"/repos/{s.org}/{key}/collaborators/{login}", json={"permission": "read"}
            ),
            remove=lambda login, key=r.key: http.delete(
                f"/repos/{s.org}/{key}/collaborators/{login}"
            ),
        )  # fmt: skip
    # Each team's repos: the ones it writes to.
    for t in s.teams:
        tid = team_ids.get(t.key)
        if tid is None:
            continue
        have = {repo["name"] for repo in _pages(http, f"/teams/{tid}/repos")}
        want = {r.key for r in s.repos if t.key in r.writers}
        _reconcile(
            changes, "team repo", t.key, have, want,
            add=lambda key, tid=tid: http.put(f"/teams/{tid}/repos/{s.org}/{key}"),
            remove=lambda key, tid=tid: http.delete(f"/teams/{tid}/repos/{s.org}/{key}"),
        )  # fmt: skip


def _reconcile(changes: Changes, kind: str, where: str, have: set[str], want: set[str], *, add: Any, remove: Any) -> None:  # fmt: skip
    for x in sorted(want - have):
        if changes.create(kind, f"{where}: {x}"):
            check(add(x), f"add {kind} {x} to {where}")
    for x in sorted(have - want):
        if changes.change(kind, f"{where}: remove {x}"):
            check(remove(x), f"remove {kind} {x} from {where}")
    changes.same[kind] += len(have & want)


def probe(s: Structure) -> list[Probe]:
    """For each private repo, a reader and someone outside it, asking as them (``Sudo``)."""
    out = []
    accounts = [p for p in s.accounts("git") if p.active]
    teams = {t.key: t.members for t in s.teams}
    with _client() as http:
        for r in s.repos:
            inside = set(r.readers) | {m for t in r.writers for m in teams.get(t, ())}
            who_in = min(inside) if inside else None
            who_out = next((p.login for p in accounts if p.login not in inside), None)
            for who, expect in ((who_in, True), (who_out, not r.private)):
                if who is None:
                    continue
                resp = http.get(f"/repos/{s.org}/{r.key}", headers={"Sudo": who})
                out.append(Probe(f"repo {r.key}", who, expect, resp.status_code == 200))
    return out


# The first admin (R6b): only the admin, so a working one skips it.
SETUP_RERUNS = False


def admin_ready(tool: Tool) -> bool:
    with httpx.Client(base_url=tool.url, timeout=30) as http:
        return http.get("/api/v1/user", auth=(ADMIN_LOGIN, ADMIN_PASSWORD)).status_code == 200


def ensure_admin(tool: Tool, email: str) -> None:
    try:
        exec_in(
            tool.app,
            "gitea", "admin", "user", "create", "--admin",
            "--username", ADMIN_LOGIN, "--fullname", ADMIN_NAME, "--email", email,
            "--password", ADMIN_PASSWORD, "--must-change-password=false",
            user="git",
        )  # fmt: skip
    except StackError as e:  # the admin exists but its password was changed
        if "already exists" not in str(e):
            raise
        exec_in(
            tool.app,
            "gitea", "admin", "user", "change-password", "--username", ADMIN_LOGIN,
            "--password", ADMIN_PASSWORD, "--must-change-password=false",
            user="git",
        )  # fmt: skip
