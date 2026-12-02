"""BookStack (connector ``bookstack``, type docs): people, audience roles, books, permissions.

BookStack's permissions are per role, so every current person has the Editor role (they read
and edit public books), and each restricted book or page has a role ``audience-book-<key>`` or ``audience-page-<key>`` holding
its audience. A restricted book drops the fallback permissions, so only its role (and admins)
can see it. People who left keep their account with no role.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import httpx

from coworkers_devseed.seeders.base import Changes, Probe, check
from coworkers_devseed.stack import (
    ADMIN_NAME,
    ADMIN_PASSWORD,
    TOOLS,
    USER_PASSWORD,
    StackError,
    Tool,
    exec_in,
)
from coworkers_devseed.structure import Structure

EDITOR = "Editor"
# BookStack's own default Editor role may comment; this install's doesn't, so the seed adds them.
# The platform comments for someone only if their own role may (D4).
COMMENT_PERMISSIONS = ("comment-create-all", "comment-update-own", "comment-delete-own")
# The role an operator makes so the platform's bots may have API tokens to write with, and names
# in BOOKSTACK BOT_GROUPS (D40, R15c): API access only, no content.
API_ROLE = "API access"
ROLE_PREFIX = "audience-"  # the roles this seeder owns (structure.Role)
FULL = {"view": True, "create": True, "update": True, "delete": True}
NONE = {"inheriting": False, "view": False, "create": False, "update": False, "delete": False}

# BookStack makes API tokens only in its UI, so the admin's is a fixed development token,
# written with tinker. Like the passwords, it's a dev constant, not a secret.
TOKEN_ID = "seedadmintokenid0000000000000001"  # noqa: S105 - dev constant
TOKEN_SECRET = "seedadmintokensecret000000000001"  # noqa: S105 - dev constant


def bookstack_auth() -> dict[str, str]:
    return {"Authorization": f"Token {TOKEN_ID}:{TOKEN_SECRET}"}


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=f"{TOOLS['bookstack'].url}/api", headers=bookstack_auth(), timeout=60
    )


def _all(http: httpx.Client, path: str) -> Iterator[dict[str, Any]]:
    offset = 0
    while True:
        body = check(http.get(path, params={"count": 500, "offset": offset}), path).json()
        yield from body["data"]
        offset += len(body["data"])
        if not body["data"] or offset >= body["total"]:
            return


def seed(s: Structure, changes: Changes) -> None:
    with _client() as http:
        roles = _roles(http, s, changes)
        _people(http, s, changes, roles)
        _books(http, s, changes, roles)


def _roles(http: httpx.Client, s: Structure, changes: Changes) -> dict[str, int]:
    """Role name → ID: Editor and one role per restricted audience. An audience role has no
    system permissions; what it may do comes from the content permissions of its book."""
    have = {r["display_name"]: r["id"] for r in _all(http, "/roles")}
    if EDITOR not in have:
        raise StackError("bookstack has no Editor role")
    _editors_may_comment(http, have[EDITOR], changes)
    if API_ROLE in have:
        changes.ok("role")
    elif changes.create("role", API_ROLE):
        body = {"display_name": API_ROLE, "description": "API tokens, for the platform's bots.",
                "permissions": ["access-api"], "mfa_enforced": False}  # fmt: skip
        have[API_ROLE] = check(http.post("/roles", json=body), API_ROLE).json()["id"]
    wanted = {r.name for r in s.roles}
    for name in sorted(n for n in have if n.startswith(ROLE_PREFIX) and n not in wanted):
        # a book or page that's no longer restricted; its permissions are reconciled below
        if changes.change("role", f"{name}: delete"):
            check(http.delete(f"/roles/{have.pop(name)}"), f"delete role {name}")
    for role in s.roles:
        if role.name in have:
            changes.ok("role")
        elif changes.create("role", role.name):
            body = {"display_name": role.name, "description": "Who may read a restricted book or page (seed).",
                    "permissions": [], "mfa_enforced": False}  # fmt: skip
            have[role.name] = check(http.post("/roles", json=body), role.name).json()["id"]
    return have


def _editors_may_comment(http: httpx.Client, editor: int, changes: Changes) -> None:
    """BookStack replaces a role's whole list on update, so its own permissions go back too."""
    path = f"/roles/{editor}"
    have = set(check(http.get(path), EDITOR).json()["permissions"])
    missing = [p for p in COMMENT_PERMISSIONS if p not in have]
    if not missing:
        changes.ok("role")
    elif changes.change("role", f"{EDITOR}: may comment ({', '.join(missing)})"):
        check(http.put(path, json={"permissions": sorted(have | {*missing})}), EDITOR)


def _people(http: httpx.Client, s: Structure, changes: Changes, roles: dict[str, int]) -> None:
    have = {u["email"]: u for u in _all(http, "/users")}
    # Who holds which role, from the roles (a few reads) rather than from every user.
    held: dict[int, set[int]] = {}
    for name in [EDITOR, *(r.name for r in s.roles)]:
        if name in roles:
            role = check(http.get(f"/roles/{roles[name]}"), name).json()
            for u in role.get("users", []):
                held.setdefault(u["id"], set()).add(roles[name])
    for p in s.accounts("docs"):
        names = sorted(
            ([EDITOR] if p.active else [])
            + [r.name for r in s.roles if p.login in r.members and p.active]
        )
        want_roles = sorted(roles[n] for n in names if n in roles)
        user = have.get(p.email)
        if user is None:
            if changes.create("user", p.login):
                body = {"name": p.name, "email": p.email, "password": USER_PASSWORD,
                        "roles": want_roles, "send_invite": False}  # fmt: skip
                check(http.post("/users", json=body), f"create {p.login}")
            continue
        have_roles = sorted(held.get(user["id"], set()))
        if (user["name"], have_roles) == (p.name, want_roles):
            changes.ok("user")
        elif changes.change("user", f"{p.login}: roles {have_roles} → {want_roles}"):
            body = {"name": p.name, "roles": want_roles}
            check(http.put(f"/users/{user['id']}", json=body), f"edit {p.login}")


def _books(http: httpx.Client, s: Structure, changes: Changes, roles: dict[str, int]) -> None:
    have = {b["name"]: b for b in _all(http, "/books")}
    for b in s.books:
        book = have.get(b.name)
        if book is None:
            if not changes.create("book", b.key):
                continue
            body = {"name": b.name, "description": b.description}
            book = check(http.post("/books", json=body), f"create book {b.key}").json()
        elif book.get("description") != b.description:
            if changes.change("book", b.key):
                check(http.put(f"/books/{book['id']}", json={"description": b.description}), b.key)
        else:
            changes.ok("book")
        path = f"/content-permissions/book/{book['id']}"
        current = check(http.get(path), path).json()
        if b.role is None:
            want_roles: list[dict[str, Any]] = []
            want_fallback = {"inheriting": True}
        else:
            want_roles = [{"role_id": roles[b.role], **FULL}] if b.role in roles else []
            want_fallback = NONE
        have_roles = [
            {"role_id": r["role_id"], **{k: bool(r[k]) for k in FULL}}
            for r in current.get("role_permissions", [])
        ]
        fallback = current.get("fallback_permissions") or {}
        have_fallback = (
            {"inheriting": True}
            if fallback.get("inheriting", True)
            else {"inheriting": False, **{k: bool(fallback.get(k)) for k in FULL}}
        )
        if (have_roles, have_fallback) == (want_roles, want_fallback):
            changes.ok("book permissions")
        elif changes.change("book permissions", b.key):
            body = {"role_permissions": want_roles, "fallback_permissions": want_fallback}
            check(http.put(path, json=body), f"permissions of {b.key}")


def probe(s: Structure) -> list[Probe]:
    """For each book, someone in its audience and someone outside it, signed in as them, open
    its page (people have no API access): their own view is checked, not the admin's."""
    out = []
    accounts = [p for p in s.accounts("docs") if p.active]
    with _client() as admin:
        slugs = {b["name"]: b["slug"] for b in _all(admin, "/books")}
    for b in s.books:
        role = next((r for r in s.roles if r.name == b.role), None)
        inside = sorted(role.members) if role else [accounts[0].login]
        who_in = inside[0] if inside else None
        who_out = next((p.login for p in accounts if role and p.login not in role.members), None)
        for who, expect in ((who_in, True), (who_out, False)):
            if who is None or b.name not in slugs:
                continue
            http = _session(s.person(who).email)
            try:
                resp = http.get(f"/books/{slugs[b.name]}")
            finally:
                http.close()
            out.append(Probe(f"book {b.key}", who, expect, resp.status_code == 200))
    return out


def _session(email: str) -> httpx.Client:
    http = httpx.Client(base_url=TOOLS["bookstack"].url, timeout=60, follow_redirects=False)
    form = http.get("/login")
    token = re.search(r'name="_token" value="([^"]+)"', form.text)
    if token is None:
        raise StackError("bookstack's sign-in form has no CSRF token")
    resp = http.post("/login", data={"_token": token[1], "email": email, "password": USER_PASSWORD})
    if resp.status_code != 302 or resp.headers.get("location", "").endswith("/login"):
        raise StackError(f"bookstack refused {email}'s sign-in")
    return http


# The first admin (R6b) and its token; the token step reruns, so it's safe again.
SETUP_RERUNS = True


def admin_ready(tool: Tool) -> bool:
    with httpx.Client(base_url=tool.url, timeout=30) as http:
        return http.get("/api/users", headers=bookstack_auth()).status_code == 200


def ensure_admin(tool: Tool, email: str) -> None:
    artisan = ("php", "/app/www/artisan")
    # --initial takes over BookStack's default admin@admin.com instead of adding one. It exits 2
    # when another admin exists already: ours, from a run that stopped before the token step.
    try:
        exec_in(
            tool.app,
            *artisan, "bookstack:create-admin", "--initial", "--no-interaction",
            "--email", email, "--name", ADMIN_NAME, "--password", ADMIN_PASSWORD,
            user="abc",
        )  # fmt: skip
    except StackError as e:
        if "already exists" not in str(e):
            raise
    php = (
        "$u = \\BookStack\\Users\\Models\\User::where('email', getenv('SEED_EMAIL'))"
        "->firstOrFail();"
        "$t = \\BookStack\\Api\\ApiToken::where('token_id', getenv('SEED_TOKEN_ID'))"
        "->first() ?? new \\BookStack\\Api\\ApiToken();"
        "$t->token_id = getenv('SEED_TOKEN_ID'); $t->user_id = $u->id;"
        "$t->name = 'seed admin';"
        "$t->secret = \\Illuminate\\Support\\Facades\\Hash::make(getenv('SEED_TOKEN_SECRET'));"
        "$t->expires_at = '2099-12-31'; $t->save(); echo 'token ok';"
    )
    env = {
        "HOME": "/tmp",  # noqa: S108 - inside the container; tinker writes its config there
        "SEED_EMAIL": email,
        "SEED_TOKEN_ID": TOKEN_ID,
        "SEED_TOKEN_SECRET": TOKEN_SECRET,
    }
    exec_in(tool.app, *artisan, "tinker", "--execute", php, user="abc", env=env)
