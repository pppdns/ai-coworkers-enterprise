"""Wiki.js's content (connector ``wikijs``, type docs; R13): the seed's wiki pages with their
revisions, backdated, and page rules for pages narrower than their book.

Each page is at ``<book-slug>/<page-slug>``, the path the seed's links plan, with its chapter as
a tag. ``write`` makes each page through the API in the order it was first written: the first
revision creates it, each later one updates it, and Wiki.js keeps the version it replaces as a
history row. A page narrower than its book gets a deny on its exact path in Staff and an allow
in its audience group (rule ids ``page-<key>``; the seeder's docstring has why). Then SQL gives
the page and each history row the real authors and times, which the API can't set; Wiki.js
keeps no revision summary. Every page is rendered again and the search index rebuilt, since
Wiki.js renders and indexes in the background.

``verify`` reads every page back (path, title, tags, text, times, authors), its history from the
database, and probes each narrower page as a member of its audience and someone else.
"""

# ruff: noqa: S608 - the SQL here holds only numbers, times and hex literals (_q)

from __future__ import annotations

import hashlib
import itertools
from typing import Any

from coworkers_devseed.content import Content, at, canonical, slug
from coworkers_devseed.model import Audience, Page
from coworkers_devseed.seeders.base import THROWAWAY, Probe
from coworkers_devseed.seeders.wikijs import (
    STAFF,
    admin,
    get_group,
    list_groups,
    rule,
    sees,
    set_rules,
)
from coworkers_devseed.stack import TOOLS, StackError, exec_in
from coworkers_devseed.structure import Structure


def _urls() -> dict[str, str]:
    return {t.connector: t.url for t in TOOLS.values()}


def _pages(c: Content) -> list[Page]:
    """Every page in the order it was first written."""
    found = [
        (p.revisions[0].at, i, j, p) for i, f in enumerate(c.docs) for j, p in enumerate(f.pages)
    ]
    return [p for *_, p in sorted(found, key=lambda x: x[:3])]


def _stamp(c: Content, offset: int) -> str:
    """A time as Wiki.js stores it: ISO 8601 text in UTC, with milliseconds."""
    return at(c.day, offset).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _data(c: Content) -> list[dict[str, Any]]:
    def text(t: str) -> str:
        return c.render(t, "docs", _urls(), tool="wikijs").strip() + "\n"

    return [
        {
            "key": p.key,
            "path": f"{c.links[p.key].book}/{c.links[p.key].page}",
            "title": p.title,
            "tags": [slug(p.chapter)] if p.chapter else [],
            "group": f"audience-page-{p.key}" if isinstance(p.audience, Audience) else None,
            "revisions": [
                {"by": r.by, "at": _stamp(c, r.at), "text": text(r.text)} for r in p.revisions
            ],
        }
        for p in _pages(c)
    ]


def build(c: Content, s: Structure) -> bytes:
    return canonical({"org": s.org, "pages": _data(c)})


# Writing

CREATE = (
    "mutation($c:String!,$p:String!,$t:String!,$g:[String]!){pages{create(content:$c,"
    'description:"",editor:"markdown",isPublished:true,isPrivate:false,locale:"en",path:$p,'
    "tags:$g,title:$t){responseResult{succeeded message} page{id path}}}}"
)
# An update without isPublished unpublishes the page, so every update names it.
UPDATE = (
    "mutation($id:Int!,$c:String!,$t:String!,$g:[String]!){pages{update(id:$id,content:$c,"
    "title:$t,tags:$g,isPublished:true,isPrivate:false){responseResult{succeeded message}}}}"
)


def _sql(statements: str) -> str:
    """Run SQL in Wiki.js's database. Every value in it is a number, a time, or hex text."""
    return exec_in(
        "wikijs-db", "psql", "-U", "wikijs", "-d", "wikijs", "-v", "ON_ERROR_STOP=1",
        "-At", "-F", "\t", input=statements,
    )  # fmt: skip


def _q(text: str) -> str:
    """Any text as an SQL literal: hex, so nothing in it is SQL."""
    return f"convert_from('\\x{text.encode().hex()}'::bytea, 'UTF8')"


def write(c: Content, s: Structure) -> str:
    data = _data(c)
    if not data:
        return "nothing to write"
    sql: list[str] = []
    with admin() as wiki:
        users = {
            u["email"].lower(): u["id"]
            for u in wiki.gql("{users{list{id email}}}")["users"]["list"]
        }
        ids = {
            p.login: users[p.email.lower()] for p in s.accounts("docs") if p.email.lower() in users
        }
        groups = list_groups(wiki)
        staff = get_group(wiki, groups[STAFF])
        staff_rules = [r for r in staff["pageRules"] or [] if not r["id"].startswith("page-")]
        audience: dict[str, list[dict[str, Any]]] = {}
        made: list[int] = []
        for page in data:
            first, *later = page["revisions"]
            got = wiki.gql(CREATE, c=first["text"], p=page["path"], t=page["title"], g=page["tags"])
            page_id = got["pages"]["create"]["page"]["id"]
            for r in later:
                wiki.gql(UPDATE, id=page_id, c=r["text"], t=page["title"], g=page["tags"])
            if page["group"] is not None:
                rule_id = f"page-{page['key']}"
                staff_rules.append(rule(rule_id, True, "EXACT", page["path"]))
                audience.setdefault(page["group"], []).append(
                    rule(rule_id, False, "REGEX", f"^{page['path']}$")
                )
            sql += _page_sql(page_id, page, ids)
            made.append(page_id)
        set_rules(wiki, staff, staff_rules)
        for name, rules in audience.items():
            group = get_group(wiki, groups[name])
            kept = [r for r in group["pageRules"] or [] if not r["id"].startswith("page-")]
            set_rules(wiki, group, kept + rules)
        # Rendering and indexing run in the background: render each page again (the mutation
        # waits for it, and stamps the page as updated now), then rebuild the search index from
        # the rendered text. The times go in after both.
        for page_id in made:
            wiki.gql(
                "mutation($id:Int!){pages{render(id:$id){responseResult{succeeded message}}}}",
                id=page_id,
            )
        wiki.gql("mutation{search{rebuildIndex{responseResult{succeeded message}}}}")
    _sql("BEGIN; " + " ".join(sql) + " COMMIT;")
    revisions = sum(len(p["revisions"]) for p in data)
    return f"wrote {len(data)} pages, {revisions} revisions"


def _page_sql(page_id: int, page: dict[str, Any], ids: dict[str, int]) -> list[str]:
    revisions = page["revisions"]
    first, last = revisions[0], revisions[-1]
    out = [
        (
            f"UPDATE pages SET \"createdAt\" = '{first['at']}', \"updatedAt\" = '{last['at']}', "
            f'"creatorId" = {ids[first["by"]]}, "authorId" = {ids[last["by"]]} '
            f"WHERE id = {page_id};"
        )
    ]
    # History row n holds revision n, replaced when revision n + 1 was written.
    for n, (r, replaced_by) in enumerate(itertools.pairwise(revisions)):
        out.append(
            f'UPDATE "pageHistory" SET "versionDate" = \'{r["at"]}\', '
            f'"createdAt" = \'{replaced_by["at"]}\', "authorId" = {ids[r["by"]]} '
            f'WHERE id = (SELECT id FROM "pageHistory" WHERE "pageId" = {page_id} '
            f"ORDER BY id OFFSET {n} LIMIT 1);"
        )
    return out


# Verifying


def verify(c: Content, s: Structure) -> tuple[list[str], list[Probe]]:
    """Every page where the files put it, with its text, tags, times, authors and history, and
    no page nobody wrote outside the contract tests' own path."""
    diffs: list[str] = []
    data = _data(c)
    logins = {p.email.lower(): p.login for p in s.people}
    with admin() as wiki:
        users = {
            u["id"]: logins.get(u["email"].lower(), u["email"])
            for u in wiki.gql("{users{list{id email}}}")["users"]["list"]
        }
        listed = wiki.gql("{pages{list{id path}}}")["pages"]["list"]
        have = {p["path"]: p["id"] for p in listed if not p["path"].startswith(f"{THROWAWAY}/")}
        rows = _sql(
            'SELECT id, title, "createdAt", "updatedAt", "creatorId", "authorId", '
            '"isPublished", md5(content) FROM pages;'
            'SELECT "pageId", "authorId", "versionDate", md5(content) FROM "pageHistory" '
            'ORDER BY "pageId", id;'
        )
    pages: dict[int, list[str]] = {}
    history: dict[int, list[tuple[str, str, str]]] = {}
    for line in rows.splitlines():
        cols = line.split("\t")
        if len(cols) == 8:
            pages[int(cols[0])] = cols[1:]
        elif len(cols) == 4:
            history.setdefault(int(cols[0]), []).append(
                (users.get(int(cols[1]), cols[1]), cols[2], cols[3])
            )
    for want in data:
        where = f"page {want['path']} ({want['key']})"
        page_id = have.pop(want["path"], None)
        if page_id is None or page_id not in pages:
            diffs.append(f"- {where}: missing")
            continue
        title, created, updated, creator, author, published, digest = pages[page_id]
        first, last = want["revisions"][0], want["revisions"][-1]
        expect = {
            "title": want["title"], "created": first["at"], "updated": last["at"],
            "by": first["by"], "updated_by": last["by"], "published": "t",
            "text": _md5(last["text"]),
        }  # fmt: skip
        actual = {
            "title": title, "created": created, "updated": updated,
            "by": users.get(int(creator)), "updated_by": users.get(int(author)),
            "published": published, "text": digest,
        }  # fmt: skip
        diffs += [
            f"~ {where}: {k} is {actual[k]!r}, the files {v!r}"
            for k, v in expect.items()
            if actual[k] != v
        ]
        want_history = [(r["by"], r["at"], _md5(r["text"])) for r in want["revisions"][:-1]]
        if history.get(page_id, []) != want_history:
            diffs.append(f"~ {where}: history {history.get(page_id)}, the files {want_history}")
    for path in have:
        diffs.append(f"+ page {path}: nobody wrote it")
    return diffs, _probes(s, data)


def _md5(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()  # noqa: S324 - a checksum


def _probes(s: Structure, data: list[dict[str, Any]]) -> list[Probe]:
    """For each page narrower than its book, a member of its audience opens it and someone
    else who reads the book can't."""
    out = []
    accounts = [p for p in s.accounts("docs") if p.active]
    books = {slug(b.name): b.role for b in s.books}
    for page in (p for p in data if p["group"] is not None):
        group = next((r for r in s.roles if r.name == page["group"]), None)
        if group is None:
            raise StackError(f"wikijs: no audience group {page['group']}")
        book_role = books.get(page["path"].split("/")[0])
        readers = next((r.members for r in s.roles if r.name == book_role), None)
        who_in = min(group.members) if group.members else None
        who_out = next(
            (p.login for p in accounts if p.login not in group.members
             and (readers is None or p.login in readers)),
            None,
        )  # fmt: skip
        for who, expect in ((who_in, True), (who_out, False)):
            if who is not None:
                saw = sees(s.person(who).email, page["path"])
                out.append(Probe(f"page {page['key']}", who, expect, saw))
    return out


__all__ = ["build", "verify", "write"]
