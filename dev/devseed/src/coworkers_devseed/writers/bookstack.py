"""BookStack's content (connector ``bookstack``, type docs; R7d): chapters and pages with their
revisions, backdated, and page permissions narrower than the book's.

``write`` makes each page through the API in the order it was first written: the first
revision creates it (in its chapter, made on first use), each later one is an update, which
the wiki stores as a revision. A page narrower than its book gets only its audience role
(``audience-page-<key>``, made by the structure) and no fallback. Then one SQL update gives
every page, revision and chapter its real authors and times, which the API can't set: the
revisions' summaries, and the books' times from their pages. The activity the writing logged
(today, as the admin) is dropped, so the wiki's recent activity doesn't claim it.

``verify`` reads every page back (book, chapter, slug, text, times, authors), its revisions
from the database, and probes a narrower page as a member of its audience and someone else
who reads the book.
"""

# ruff: noqa: S608 - the SQL here holds only numbers, times and hex literals (_q)

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from typing import Any

import httpx

from coworkers_devseed.content import Content, at, canonical, slug
from coworkers_devseed.model import Audience, Page
from coworkers_devseed.seeders.base import THROWAWAY, Probe, check
from coworkers_devseed.seeders.bookstack import FULL, NONE, _session, bookstack_auth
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
    return at(c.day, offset).strftime("%Y-%m-%d %H:%M:%S")


def _data(c: Content) -> list[dict[str, Any]]:
    books = {b.key: b.name for b in c.places.books}
    return [
        {
            "key": p.key,
            "book": books[p.book],
            "book_slug": c.links[p.key].book,
            "chapter": p.chapter,
            "title": p.title,
            "slug": c.links[p.key].page,
            "role": f"audience-page-{p.key}" if isinstance(p.audience, Audience) else None,
            "revisions": [
                {
                    "by": r.by,
                    "at": _stamp(c, r.at),
                    "text": c.render(r.text, "docs", _urls()).strip() + "\n",
                    "summary": c.render(r.summary, "docs", _urls()).strip(),
                }
                for r in p.revisions
            ],
        }
        for p in _pages(c)
    ]


def build(c: Content, s: Structure) -> bytes:
    return canonical({"org": s.org, "pages": _data(c)})


# Writing


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=f"{TOOLS['bookstack'].url}/api", headers=bookstack_auth(), timeout=120
    )


def _all(http: httpx.Client, path: str) -> Iterator[dict[str, Any]]:
    offset = 0
    while True:
        body = check(http.get(path, params={"count": 500, "offset": offset}), path).json()
        yield from body["data"]
        offset += len(body["data"])
        if not body["data"] or offset >= body["total"]:
            return


def _sql(statements: str) -> str:
    """Run SQL in the wiki's database. Every value in it is a number, a time, or text as a hex
    literal (``_q``)."""
    return exec_in(  # on standard input: a long write would pass the argument limit
        "wiki-db", "mariadb", "-ubookstack", "-pbookstackpass", "bookstack", "-N", "-B",
        input=statements,
    )  # fmt: skip


def _q(text: str) -> str:
    """Any text as an SQL literal: hex, so nothing in it is SQL."""
    return f"CONVERT(X'{text.encode().hex()}' USING utf8mb4)" if text else "''"


def write(c: Content, s: Structure) -> str:
    data = _data(c)
    if not data:
        return "nothing to write"
    sql: list[str] = []
    since = int(_sql("SELECT COALESCE(MAX(id), 0) FROM activities;").strip() or 0)
    with _client() as http:
        users = {u["email"]: u["id"] for u in _all(http, "/users")}
        ids = {p.login: users[p.email] for p in s.accounts("docs") if p.email in users}
        found = list(_all(http, "/books"))
        books = {b["name"]: b["id"] for b in found}
        slugs = {b["name"]: b["slug"] for b in found}
        for book, planned in sorted({(pg["book"], pg["book_slug"]) for pg in data}):
            if slugs[book] != planned:  # every link to its pages would break
                raise StackError(
                    f"bookstack: book {book!r} has slug {slugs[book]!r}, planned {planned!r}"
                )
        roles = {r["display_name"]: r["id"] for r in _all(http, "/roles")}
        chapters: dict[tuple[str, str], int] = {}
        first_in: dict[int, dict[str, Any]] = {}
        for page in data:
            book = books[page["book"]]
            where: dict[str, int] = {"book_id": book}
            if page["chapter"] is not None:
                ch = (page["book"], page["chapter"])
                if ch not in chapters:
                    body = {"book_id": book, "name": page["chapter"]}
                    chapters[ch] = check(http.post("/chapters", json=body), f"chapter {ch}").json()[
                        "id"
                    ]
                    first_in[chapters[ch]] = page
                where = {"chapter_id": chapters[ch]}
            first, *later = page["revisions"]
            body = {**where, "name": page["title"], "markdown": first["text"]}
            made = check(http.post("/pages", json=body), f"page {page['key']}").json()
            for r in later:
                body = {"name": page["title"], "markdown": r["text"]}
                check(http.put(f"/pages/{made['id']}", json=body), f"page {page['key']}")
            if made["slug"] != page["slug"]:
                raise StackError(
                    f"bookstack: {page['key']} got slug {made['slug']!r}, planned {page['slug']!r}"
                )
            if page["role"] is not None:
                body = {"role_permissions": [{"role_id": roles[page["role"]], **FULL}],
                        "fallback_permissions": NONE}  # fmt: skip
                path = f"/content-permissions/page/{made['id']}"
                check(http.put(path, json=body), f"permissions of {page['key']}")
            sql += _page_sql(made["id"], page, ids)
        for chapter, page in first_in.items():  # made by its first page's author
            who = ids[page["revisions"][0]["by"]]
            sql.append(
                f"UPDATE entities SET created_by = {who}, updated_by = {who}, owned_by = {who} "
                f"WHERE id = {chapter} AND type = 'chapter';"
            )
            sql.append(
                "UPDATE entities ch JOIN (SELECT chapter_id, MIN(created_at) c, MAX(updated_at) u "
                f"FROM entities WHERE chapter_id = {chapter} AND type = 'page') p "
                f"ON p.chapter_id = ch.id SET ch.created_at = p.c, ch.updated_at = p.u "
                f"WHERE ch.id = {chapter};"
            )
    for book in books.values():  # a book's times follow its pages, when it has any
        sql.append(
            "UPDATE entities b JOIN (SELECT book_id, MIN(created_at) c, MAX(updated_at) u FROM "
            f"entities WHERE book_id = {book} AND type = 'page') p ON p.book_id = b.id "
            f"SET b.created_at = LEAST(b.created_at, p.c), b.updated_at = p.u WHERE b.id = {book};"
        )
    # what this write logged, as the admin, today; the structure's own activity stays
    sql.append(f"DELETE FROM activities WHERE id > {since};")
    _sql("START TRANSACTION; " + " ".join(sql) + " COMMIT;")
    revisions = sum(len(p["revisions"]) for p in data)
    return f"wrote {len(data)} pages, {revisions} revisions, {len(chapters)} chapters"


def _page_sql(page_id: int, page: dict[str, Any], ids: dict[str, int]) -> list[str]:
    first, last = page["revisions"][0], page["revisions"][-1]
    out = [
        (
            f"UPDATE entities SET created_at = '{first['at']}', updated_at = '{last['at']}', "
            f"created_by = {ids[first['by']]}, updated_by = {ids[last['by']]}, "
            f"owned_by = {ids[first['by']]} WHERE id = {page_id} AND type = 'page';"
        )
    ]
    for n, r in enumerate(page["revisions"], start=1):
        out.append(
            f"UPDATE page_revisions SET created_at = '{r['at']}', updated_at = '{r['at']}', "
            f"created_by = {ids[r['by']]}, summary = {_q(r['summary'])} "
            f"WHERE page_id = {page_id} AND revision_number = {n};"
        )
    return out


# Verifying


def verify(c: Content, s: Structure) -> tuple[list[str], list[Probe]]:
    """Every page where the files put it, with its text, times, authors and revisions, and no
    page nobody wrote outside the contract tests' book."""
    diffs: list[str] = []
    data = _data(c)
    with _client() as http:
        logins = {p.email.lower(): p.login for p in s.people}  # BookStack knows people by email
        users = {
            u["id"]: logins.get(u["email"].lower(), u["email"].split("@")[0])
            for u in _all(http, "/users")
        }
        books = {b["id"]: b["slug"] for b in _all(http, "/books")}
        chapters = {ch["id"]: ch["name"] for ch in _all(http, "/chapters")}
        # Every page but the contract tests' (scripts/test-layer), in their own book.
        have = {
            (books.get(p["book_id"]), p["slug"]): p
            for p in _all(http, "/pages")
            if books.get(p["book_id"]) != THROWAWAY
        }
        rows = _sql(
            "SELECT page_id, revision_number, created_by, "
            "DATE_FORMAT(created_at, '%Y-%m-%d %H:%i:%S'), HEX(COALESCE(summary, '')), "
            "MD5(markdown) FROM page_revisions WHERE type = 'version' "
            "ORDER BY page_id, revision_number;"
        )
        revisions: dict[int, list[tuple[str, str, str, str]]] = {}
        for line in rows.splitlines():
            page_id, _, by, when, summary, digest = line.split("\t")
            text = bytes.fromhex(summary).decode()
            # NULL: a deleted user's, such as the contract tests' bots (scripts/test-layer).
            revisions.setdefault(int(page_id), []).append(
                (users.get(int(by), by) if by.isdigit() else by, when, text, digest)
            )
        for want in data:
            where = f"page {want['book_slug']}/{want['slug']} ({want['key']})"
            got = have.pop((want["book_slug"], want["slug"]), None)
            if got is None:
                diffs.append(f"- {where}: missing")
                continue
            full = check(http.get(f"/pages/{got['id']}"), where).json()
            first, last = want["revisions"][0], want["revisions"][-1]
            expect = {
                "title": want["title"], "chapter": want["chapter"], "text": last["text"].strip(),
                "created": first["at"], "updated": last["at"], "by": first["by"],
                "updated_by": last["by"],
            }  # fmt: skip
            actual = {
                "title": full["name"], "chapter": chapters.get(full.get("chapter_id") or 0),
                "text": (full.get("markdown") or "").strip(),
                "created": full["created_at"][:19].replace("T", " "),
                "updated": full["updated_at"][:19].replace("T", " "),
                "by": users.get(full["created_by"]["id"]),
                "updated_by": users.get(full["updated_by"]["id"]),
            }  # fmt: skip
            diffs += [
                f"~ {where}: {k} is {actual[k]!r}, the files {v!r}"
                for k, v in expect.items()
                if actual[k] != v
            ]
            # the wiki keeps each revision's markdown trimmed
            want_revisions = [
                (
                    r["by"],
                    r["at"],
                    r["summary"],
                    hashlib.md5(r["text"].strip().encode()).hexdigest(),  # noqa: S324 - a checksum
                )
                for r in want["revisions"]
            ]
            if revisions.get(got["id"], []) != want_revisions:
                diffs.append(
                    f"~ {where}: revisions {revisions.get(got['id'])}, the files {want_revisions}"
                )
        for book, page_slug in have:
            diffs.append(f"+ page {book}/{page_slug}: nobody wrote it")
    return diffs, _probes(c, s, data)


def _probes(c: Content, s: Structure, data: list[dict[str, Any]]) -> list[Probe]:
    """For each page narrower than its book, a member of its audience opens it and someone who
    reads the book but isn't in it can't."""
    out = []
    accounts = [p for p in s.accounts("docs") if p.active]
    for page in (p for p in data if p["role"] is not None):
        role = next(r for r in s.roles if r.name == page["role"])
        book_role = next((b.role for b in s.books if b.name == page["book"]), None)
        readers = next((r.members for r in s.roles if r.name == book_role), None)
        who_in = min(role.members) if role.members else None
        who_out = next(
            (p.login for p in accounts if p.login not in role.members
             and (readers is None or p.login in readers)),
            None,
        )  # fmt: skip
        for who, expect in ((who_in, True), (who_out, False)):
            if who is None:
                continue
            http = _session(s.person(who).email)
            try:
                resp = http.get(f"/books/{page['book_slug']}/page/{page['slug']}")
            finally:
                http.close()
            out.append(Probe(f"page {page['key']}", who, expect, resp.status_code == 200))
    return out


__all__ = ["build", "slug", "verify", "write"]
