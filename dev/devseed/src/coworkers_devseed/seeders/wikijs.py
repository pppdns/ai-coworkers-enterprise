"""Wiki.js 2.5 (connector ``wikijs``, type docs; R13): people, groups and page rules.

Wiki.js has no books: a book is a path prefix, ``<book-slug>/``, so a page keeps the link the
seed plans for it (``<book-slug>/<page-slug>``). Permissions are groups with page rules, and
Wiki.js decides with the longest rule path, then the match kind, then deny over allow:

- ``Staff`` holds every current person, with the permissions people have (read and write pages,
  read and write comments) and an allow on every path, and a deny on ``<book>/`` for each
  restricted book (rule id ``book-<key>``).
- Each restricted book's audience role is a group allowing ``REGEX ^<book>/``, one character
  longer than the deny, so its members win it back.
- A page narrower than its book (the writer's, rule id ``page-<key>``) gets a deny on
  ``EXACT <book>/<page>`` in Staff and ``REGEX ^<book>/<page>$`` in its audience group.

The seeder owns the ``book-`` rules and the root rule; the writer owns the ``page-`` rules.
People who left keep their account with no group, so they see nothing. Wiki.js's own Guests
group, which lets anyone who isn't signed in read every page, gets no permission or rule: the
company's wiki is for its staff.

Wiki.js limits sign-ins to five a minute per address, and probes sign in as many people, so the
seed's Wiki.js trusts the forwarded address and each sign-in names its own. It also searches
with its PostgreSQL engine, which searches page text (the default engine only titles).
"""

from __future__ import annotations

import functools
import random
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx

from coworkers_devseed import structure
from coworkers_devseed.content import slug
from coworkers_devseed.seeders.base import Changes, Probe
from coworkers_devseed.stack import (
    ADMIN_LOGIN,
    ADMIN_PASSWORD,
    TOOLS,
    USER_PASSWORD,
    StackError,
    Tool,
)
from coworkers_devseed.structure import Structure

STAFF = "Staff"  # every current person; the platform's PUBLIC_GROUP in development
GUESTS = "Guests"  # Wiki.js's own, for people who aren't signed in
TESTERS = "Platform testers"  # the Wiki.js layer check's own group (scripts/test-layer)
# What people may do, as BookStack's Editor role allows: read and edit pages, comment.
PERMISSIONS = [
    "read:pages", "write:pages", "read:source", "read:history", "read:assets",
    "read:comments", "write:comments",
]  # fmt: skip
ROOT = {"id": "root", "deny": False, "match": "START", "path": ""}
SEEDED = ("root", "book-")  # the seeder's rules in Staff; the writer's start with "page-"

# The first admin (R6b) only: a working admin skips it.
SETUP_RERUNS = False


class Wiki:
    """Wiki.js's GraphQL API as one signed-in user."""

    def __init__(self, jwt: str, url: str | None = None) -> None:
        self.url = url or TOOLS["wikijs"].url
        self.http = httpx.Client(
            base_url=self.url, headers={"Authorization": f"Bearer {jwt}"}, timeout=120
        )
        self.jwt = jwt

    def close(self) -> None:
        self.http.close()

    def gql(self, query: str, **variables: Any) -> dict[str, Any]:
        """The query's ``data``; StackError on an error or a ``responseResult`` that failed."""
        resp = self.http.post("/graphql", json={"query": query, "variables": variables})
        if resp.status_code != 200:
            raise StackError(f"wikijs: HTTP {resp.status_code}: {resp.text[:300]}")
        body = resp.json()
        if body.get("errors"):
            raise StackError(f"wikijs: {body['errors'][0].get('message')}")
        _results(body.get("data") or {})
        return body["data"]


def _results(node: Any) -> None:
    if isinstance(node, dict):
        result = node.get("responseResult")
        if isinstance(result, dict) and not result.get("succeeded"):
            raise StackError(f"wikijs: {result.get('message')}")
        for value in node.values():
            _results(value)


def address() -> str:
    """A made-up client address, so each sign-in has its own rate limit (the seed's own
    Wiki.js trusts the forwarded one)."""
    return f"10.{random.randint(0, 255)}.{random.randint(0, 255)}.{random.randint(1, 254)}"  # noqa: S311


def sign_in(email: str, password: str, url: str | None = None) -> str | None:
    """A JWT for the user, or None when Wiki.js refuses the password."""
    query = (
        "mutation($u:String!,$p:String!){authentication{login(username:$u,password:$p,"
        'strategy:"local"){responseResult{succeeded message} jwt}}}'
    )
    resp = httpx.post(
        f"{url or TOOLS['wikijs'].url}/graphql",
        headers={"X-Forwarded-For": address()},
        json={"query": query, "variables": {"u": email, "p": password}},
        timeout=60,
    )
    if resp.status_code != 200:
        return None
    login = ((resp.json().get("data") or {}).get("authentication") or {}).get("login") or {}
    return login.get("jwt") if (login.get("responseResult") or {}).get("succeeded") else None


@functools.cache
def admin_email() -> str:
    """The admin's email, which Wiki.js signs in with (``Tool.admin_by_email``)."""
    root = Path(__file__).parents[5]
    return f"{ADMIN_LOGIN}@{structure.load(root / 'dev' / 'seed').domain}"


@contextmanager
def admin() -> Generator[Wiki]:
    jwt = sign_in(admin_email(), ADMIN_PASSWORD)
    if jwt is None:
        raise StackError("wikijs: the admin can't sign in")
    wiki = Wiki(jwt)
    try:
        yield wiki
    finally:
        wiki.close()


def admin_ready(tool: Tool) -> bool:
    try:
        return sign_in(admin_email(), ADMIN_PASSWORD, tool.url) is not None
    except httpx.HTTPError:
        return False


def ensure_admin(tool: Tool, email: str) -> None:
    """Wiki.js's setup step makes the first admin and restarts into the wiki."""
    page = httpx.get(tool.url, timeout=30)
    if "Wiki.js Setup" in page.text:
        body = {
            "adminEmail": email,
            "adminPassword": ADMIN_PASSWORD,
            "adminPasswordConfirm": ADMIN_PASSWORD,
            "siteUrl": tool.url,
            "telemetry": False,
        }
        resp = httpx.post(f"{tool.url}/finalize", json=body, timeout=120)
        if resp.status_code != 200 or not resp.json().get("ok"):
            raise StackError(f"wikijs: setup failed: {resp.text[:300]}")
    for _ in range(60):  # it restarts into the wiki, dropping connections meanwhile
        try:
            if sign_in(email, ADMIN_PASSWORD, tool.url) is not None:
                return
        except httpx.HTTPError:
            pass
        time.sleep(2)
    raise StackError("wikijs: set up, but the admin can't sign in")


# Seeding


def seed(s: Structure, changes: Changes) -> None:
    with admin() as wiki:
        _settings(wiki, changes)
        _guests(wiki, changes)
        groups = _groups(wiki, s, changes)
        _people(wiki, s, changes, groups)


def _settings(wiki: Wiki, changes: Changes) -> None:
    config = wiki.gql("{site{config{securityTrustProxy}}}")["site"]["config"]
    if config["securityTrustProxy"]:
        changes.ok("setting")
    elif changes.change("setting", "trust the forwarded address (sign-in limits)"):
        wiki.gql(
            "mutation{site{updateConfig(securityTrustProxy:true){responseResult{succeeded "
            "message}}}}"
        )
    engines = wiki.gql("{search{searchEngines{key isEnabled}}}")["search"]["searchEngines"]
    if any(e["key"] == "postgres" and e["isEnabled"] for e in engines):
        changes.ok("setting")
    elif changes.change("setting", "search with the PostgreSQL engine"):
        wiki.gql(
            "mutation($e:[SearchEngineInput]){search{updateSearchEngines(engines:$e)"
            "{responseResult{succeeded message}}}}",
            e=[
                {"key": "postgres", "isEnabled": True,
                 "config": [{"key": "dictLanguage", "value": '{"v":"english"}'}]},
                {"key": "db", "isEnabled": False, "config": []},
            ],
        )  # fmt: skip


def _guests(wiki: Wiki, changes: Changes) -> None:
    """Nothing for people who aren't signed in (Wiki.js lets them read every page)."""
    guests = get_group(wiki, list_groups(wiki)[GUESTS])
    if not guests["permissions"] and not guests["pageRules"]:
        changes.ok("group")
    elif changes.change("group", f"{GUESTS}: no access"):
        wiki.gql(
            "mutation($id:Int!,$n:String!){groups{update(id:$id,name:$n,redirectOnLogin:\"/login\","
            "permissions:[],pageRules:[]){responseResult{succeeded message}}}}",
            id=guests["id"], n=guests["name"],
        )  # fmt: skip


def rule(rule_id: str, deny: bool, match: str, path: str) -> dict[str, Any]:
    return {"id": rule_id, "deny": deny, "match": match, "roles": PERMISSIONS, "path": path,
            "locales": []}  # fmt: skip


def list_groups(wiki: Wiki) -> dict[str, int]:
    found = wiki.gql("{groups{list{id name}}}")["groups"]["list"]
    return {g["name"]: g["id"] for g in found}


def get_group(wiki: Wiki, group_id: int) -> dict[str, Any]:
    query = (
        "query($id:Int!){groups{single(id:$id){id name permissions "
        "pageRules{id deny match roles path locales}}}}"
    )
    return wiki.gql(query, id=group_id)["groups"]["single"]


def set_rules(wiki: Wiki, group: dict[str, Any], rules: list[dict[str, Any]]) -> None:
    wiki.gql(
        "mutation($id:Int!,$n:String!,$p:[String]!,$r:[PageRuleInput]!){groups{update(id:$id,"
        'name:$n,redirectOnLogin:"/",permissions:$p,pageRules:$r){responseResult{succeeded '
        "message}}}}",
        id=group["id"], n=group["name"], p=PERMISSIONS, r=rules,
    )  # fmt: skip


def _norm(rules: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    return sorted(
        (r["id"], r["deny"], r["match"], tuple(sorted(r["roles"])), r["path"]) for r in rules
    )


def _groups(wiki: Wiki, s: Structure, changes: Changes) -> dict[str, int]:
    """Group name → ID: Staff and one group per restricted audience, each with its rules. An
    audience group's own page rules are the seeder's (a book's) or the writer's (a page's)."""
    have = list_groups(wiki)
    wanted = {STAFF, *(r.name for r in s.roles)}
    for name in sorted(n for n in have if n.startswith("audience-") and n not in wanted):
        if changes.change("group", f"{name}: delete"):
            wiki.gql(
                "mutation($id:Int!){groups{delete(id:$id){responseResult{succeeded message}}}}",
                id=have.pop(name),
            )
    for name in sorted(wanted):
        if name in have:
            continue
        if changes.create("group", name):
            made = wiki.gql(
                "mutation($n:String!){groups{create(name:$n){responseResult{succeeded message} "
                "group{id}}}}",
                n=name,
            )
            have[name] = made["groups"]["create"]["group"]["id"]
    if changes.dry_run and STAFF not in have:
        return have
    restricted = [b for b in s.books if b.role is not None]
    staff_rules = [rule("root", False, "START", "")] + [
        rule(f"book-{b.key}", True, "START", f"{slug(b.name)}/") for b in restricted
    ]
    own = {b.role: [rule(f"book-{b.key}", False, "REGEX", f"^{slug(b.name)}/")] for b in restricted}
    for name in sorted(wanted):
        if name not in have:
            continue
        group = get_group(wiki, have[name])
        current = group.get("pageRules") or []
        others = [r for r in current if not r["id"].startswith(SEEDED)]  # the writer's
        mine = staff_rules if name == STAFF else own.get(name, [])
        want = others + mine
        if _norm(current) == _norm(want) and sorted(group["permissions"]) == sorted(PERMISSIONS):
            changes.ok("group")
        elif changes.change("group", f"{name}: rules"):
            set_rules(wiki, group, want)
    return have


def _people(wiki: Wiki, s: Structure, changes: Changes, groups: dict[str, int]) -> None:
    """Each person's account and their groups. The layer check's own group (``TESTERS``) isn't
    drift; any other group the seed didn't give them, such as Administrators, is."""
    testers = groups.get(TESTERS)
    query = "{users{list{id email name}}}"
    have = {u["email"].lower(): u for u in wiki.gql(query)["users"]["list"]}
    for p in s.accounts("docs"):
        names = ([STAFF] if p.active else []) + [
            r.name for r in s.roles if p.login in r.members and p.active
        ]
        want = sorted(groups[n] for n in names if n in groups)
        user = have.get(p.email.lower())
        if user is None:
            if changes.create("user", p.login):
                wiki.gql(
                    "mutation($e:String!,$n:String!,$pw:String!,$g:[Int]!){users{create(email:$e,"
                    'name:$n,passwordRaw:$pw,providerKey:"local",groups:$g,'
                    "mustChangePassword:false,sendWelcomeEmail:false){responseResult{succeeded "
                    "message}}}}",
                    e=p.email, n=p.name, pw=USER_PASSWORD, g=want,
                )  # fmt: skip
            continue
        full = wiki.gql("query($id:Int!){users{single(id:$id){name groups{id}}}}", id=user["id"])[
            "users"
        ]["single"]
        have_groups = sorted(g["id"] for g in full["groups"] if g["id"] != testers)
        if (full["name"], have_groups) == (p.name, want):
            changes.ok("user")
        elif changes.change("user", f"{p.login}: groups {have_groups} → {want}"):
            wiki.gql(
                "mutation($id:Int!,$n:String!,$g:[Int]){users{update(id:$id,name:$n,groups:$g)"
                "{responseResult{succeeded message}}}}",
                id=user["id"], n=p.name, g=want,
            )  # fmt: skip


# Probing


def sees(email: str | None, path: str) -> bool:
    """Whether the person, signed in as themselves, may open the page (Wiki.js's own answer);
    with no email, someone who isn't signed in."""
    cookies = {}
    if email is not None:
        jwt = sign_in(email, USER_PASSWORD)
        if jwt is None:
            raise StackError(f"wikijs: {email} can't sign in")
        cookies["jwt"] = jwt
    resp = httpx.get(f"{TOOLS['wikijs'].url}/{path}", cookies=cookies, timeout=60)
    if resp.status_code not in (200, 403):
        raise StackError(f"wikijs: /{path} as {email}: HTTP {resp.status_code}")
    return resp.status_code == 200


def probe(s: Structure) -> list[Probe]:
    """For each restricted book with a page, someone in its audience and someone outside open
    that page as themselves."""
    out = []
    accounts = [p for p in s.accounts("docs") if p.active]
    with admin() as wiki:
        paths = [p["path"] for p in wiki.gql("{pages{list{path}}}")["pages"]["list"]]
    for b in s.books:
        if b.role is None:
            continue
        page = next((p for p in sorted(paths) if p.startswith(f"{slug(b.name)}/")), None)
        role = next((r for r in s.roles if r.name == b.role), None)
        if page is None or role is None:
            continue
        who_in = min(role.members) if role.members else None
        who_out = next((p.login for p in accounts if p.login not in role.members), None)
        for who, expect in ((who_in, True), (who_out, False)):
            if who is not None:
                out.append(Probe(f"book {b.key}", who, expect, sees(s.person(who).email, page)))
        out.append(Probe(f"book {b.key}", "(not signed in)", False, sees(None, page)))
    return out
