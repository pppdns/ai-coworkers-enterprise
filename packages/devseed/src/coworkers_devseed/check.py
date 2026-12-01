"""The offline seed check (R5): every file parses, and the seed is consistent across files.

It reads only the folder, so it runs in a second. Each problem names its file and the path
inside it. The rules are listed in ``dev/seed/README.md``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import BaseModel, ValidationError

from coworkers_devseed.content import slug
from coworkers_devseed.model import (
    CONTENT_KINDS,
    MINUTES_PER_DAY,
    Audience,
    ChatFile,
    Company,
    DocsFile,
    GitFile,
    People,
    Places,
    Repo,
    Storyline,
    Teams,
    Ticket,
    TicketFile,
    Visibility,
    show,
)

CANARY = re.compile(r"CANARY-[A-Z0-9]+(?:-[A-Z0-9]+)*")
PLACEHOLDER = re.compile(r"\{([a-z]+):([^\s}]+)\}")  # {ref:key} and {date:-21d}
DATE = re.compile(r"^[+-]\d+d$")
MENTION = re.compile(r"(?<![\w.@/])@([a-z]+(?:\.[a-z]+)+)\b")
EMAIL_HOST = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
URL_HOST = re.compile(r"\bhttps?://([^/\s:)>\]\"'`]+)", re.IGNORECASE)
WORKDAY = (7 * 60, 21 * 60)  # local minutes a person writes in: 07:00 to 21:00
PLACE_TYPES = {"channels": "chat", "repos": "git", "projects": "tickets", "books": "docs"}
CODEOWNER = re.compile(r"@([\w.-]+)/([a-z0-9-]+)")
# A lowercase top-level domain, so code such as `logging.INFO` isn't one.
BARE_DOMAIN = re.compile(
    r"(?<![\w.@/-])(?:[\w-]+\.)+(?:com|net|org|io|co|dev|app|ai|cloud|biz|info)(?![\w.-])"
)


@dataclass(frozen=True)
class Problem:
    file: str
    path: str
    message: str

    def __str__(self) -> str:
        return (
            f"{self.file}: {self.path}: {self.message}"
            if self.path
            else f"{self.file}: {self.message}"
        )


@dataclass
class Content:
    """One content object anyone can link to with ``{ref:key}``."""

    file: str
    path: str
    kind: str  # thread, pr, ticket or page
    created: int
    audience: frozenset[str] | None  # None: everyone at the company
    storyline: str | None  # the storyline of its file; None for background content


@dataclass
class Report:
    problems: list[Problem] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)


def check(root: Path) -> Report:
    return _Checker(root).run()


class _Checker:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.report = Report()
        self.problems = self.report.problems
        self.content: dict[str, Content] = {}
        self.canaries: dict[str, tuple[str, str]] = {}  # canary → where restricted text has it
        self.posted: dict[tuple[str, str, int], str] = {}  # (place, by, at) → the post's path
        self.slugs: dict[tuple[str, str], str] = {}  # (book, page slug) → the page's path
        self.branches: dict[tuple[str, str], str] = {}  # (repo, PR branch) → the PR's path
        self.relations: dict[frozenset[str], str] = {}  # the two tickets → the link's path
        self.order: dict[str, set[str]] = {}  # blocks and precedes: ticket → the ones after it
        self.kind: str | None = None  # the connector type being checked, for `no_access`

    # Reading

    def problem(self, file: str, path: str, message: str) -> None:
        self.problems.append(Problem(file, path, message))

    def read[M: BaseModel](self, rel: str, model: type[M]) -> tuple[M | None, Any]:
        path = self.root / rel
        try:
            raw = yaml.safe_load(path.read_text())
        except OSError as e:
            self.problem(rel, "", f"can't read it: {e.strerror}")
            return None, None
        except yaml.YAMLError as e:
            self.problem(rel, "", f"not valid YAML: {e}")
            return None, None
        try:
            return model.model_validate(raw), raw
        except ValidationError as e:
            for err in e.errors():
                self.problem(rel, _loc(err["loc"]), err["msg"])
            return None, raw

    def run(self) -> Report:
        company, raw_company = self.read("company.yaml", Company)
        people, raw_people = self.read("people.yaml", People)
        teams, raw_teams = self.read("teams.yaml", Teams)
        places, raw_places = self.read("places.yaml", Places)
        raws: list[tuple[str, Any]] = [
            ("company.yaml", raw_company),
            ("people.yaml", raw_people),
            ("teams.yaml", raw_teams),
            ("places.yaml", raw_places),
        ]
        storylines: list[tuple[str, Storyline]] = []
        for path in sorted((self.root / "storylines").glob("*.yaml")):
            rel = path.relative_to(self.root).as_posix()
            story, raw = self.read(rel, Storyline)
            raws.append((rel, raw))
            if story is not None:
                storylines.append((rel, story))
        content: list[tuple[str, BaseModel]] = []
        for kind, model in CONTENT_KINDS.items():
            for path in sorted((self.root / "content" / kind).glob("*.yaml")):
                rel = path.relative_to(self.root).as_posix()
                parsed, raw = self.read(rel, model)
                raws.append((rel, raw))
                if parsed is not None:
                    content.append((rel, parsed))

        self.text_rules(raws)
        if company is None or people is None or teams is None or places is None:
            return self.report  # the cross-file rules need all four
        self.org = _Org(self, company, people, teams, places)
        self.org.check()
        for rel, parsed in content:
            self.index(rel, parsed)
        for rel, parsed in content:
            self.check_content(rel, parsed)
        self.check_codeowners(content)
        with_content = {getattr(parsed, "storyline", None) for _, parsed in content}
        story_keys = self.check_storylines(storylines, with_content)
        for rel, parsed in content:
            story = getattr(parsed, "storyline", None)
            if story is not None and story not in story_keys:
                self.problem(rel, "storyline", f"no storyline {story!r}")
        self.count(people, teams, places, storylines, content)
        return self.report

    # Rules on every text value: names and domains that must not appear

    def text_rules(self, raws: Iterable[tuple[str, Any]]) -> None:
        deny = _denylist(self.root / "denylist.txt")
        for rel, raw in raws:
            for path, text in _strings(raw):
                if deny is not None and (m := deny.search(text)):
                    self.problem(rel, path, f"names {m[0]!r}, which is on denylist.txt")
                for host in [*EMAIL_HOST.findall(text), *URL_HOST.findall(text)]:
                    if not host.lower().endswith(".example"):
                        self.problem(rel, path, f"{host!r} isn't an .example domain")
                if m := BARE_DOMAIN.search(text):
                    self.problem(rel, path, f"{m[0]!r} isn't an .example domain")

    # Content: index every object, then check each against the org and the others

    def index(self, rel: str, parsed: BaseModel) -> None:
        org = self.org
        entries: list[tuple[str, str, str, int, frozenset[str] | None]] = []
        story = getattr(parsed, "storyline", None)
        if isinstance(parsed, ChatFile):
            for i, t in enumerate(parsed.threads):
                if t.channel is not None:
                    channel = org.channels.get(t.channel)
                    aud = org.members(channel.audience) if channel else None
                else:
                    aud = frozenset(t.dm or ())
                entries.append((t.key, f"threads[{i}]", "thread", t.posts[0].at, aud))
        elif isinstance(parsed, GitFile):
            for i, pr in enumerate(parsed.pull_requests):
                repo = org.repos.get(pr.repo)
                aud = org.members(repo.audience) if repo else None
                entries.append((pr.key, f"pull_requests[{i}]", "pr", pr.at, aud))
        elif isinstance(parsed, TicketFile):
            for i, t in enumerate(parsed.tickets):
                entries.append((t.key, f"tickets[{i}]", "ticket", t.at, org.ticket_audience(t)))
        elif isinstance(parsed, DocsFile):
            for i, p in enumerate(parsed.pages):
                aud = org.members(p.audience)
                entries.append((p.key, f"pages[{i}]", "page", p.revisions[0].at, aud))
        for key, path, kind, created, aud in entries:
            if key in self.content:
                other = self.content[key]
                self.problem(rel, f"{path}.key", f"{key!r} is already used in {other.file}")
            else:
                self.content[key] = Content(rel, path, kind, created, aud, story)

    def check_content(self, rel: str, parsed: BaseModel) -> None:
        self.kind = next(k for k, model in CONTENT_KINDS.items() if isinstance(parsed, model))
        if isinstance(parsed, ChatFile):
            self.check_chat(rel, parsed)
        elif isinstance(parsed, GitFile):
            self.check_git(rel, parsed)
        elif isinstance(parsed, TicketFile):
            self.check_tickets(rel, parsed)
        elif isinstance(parsed, DocsFile):
            self.check_docs(rel, parsed)

    def check_chat(self, rel: str, f: ChatFile) -> None:
        org = self.org
        for i, t in enumerate(f.threads):
            here = f"threads[{i}]"
            if t.channel is not None:
                channel = org.channels.get(t.channel)
                if channel is None:
                    self.problem(rel, f"{here}.channel", f"no channel {t.channel!r}")
                    continue
                aud = org.members(channel.audience)
            else:
                for j, login in enumerate(t.dm or ()):
                    org.person(rel, f"{here}.dm[{j}]", login)
                aud = frozenset(t.dm or ())
            place = t.channel or "dm:" + ",".join(sorted(t.dm or ()))
            last = None
            for j, post in enumerate(t.posts):
                p = f"{here}.posts[{j}]"
                org.author(rel, p, post.by, post.at, aud)
                if last is not None and post.at < last:
                    self.problem(rel, f"{p}.at", f"{show(post.at)} is before the post above it")
                last = post.at
                # Chat imports take one person's posts in one place at one time as one post.
                if (seen := self.posted.get((place, post.by, post.at))) is not None:
                    self.problem(rel, f"{p}.at", f"{post.by} already posts here then ({seen})")
                self.posted[(place, post.by, post.at)] = f"{rel}: {p}"
                self.text(rel, f"{p}.text", post.text, post.at, aud, mentions=True)
                for k, r in enumerate(post.reactions):
                    org.author(rel, f"{p}.reactions[{k}]", r.by, post.at, aud, hours=False)

    def check_git(self, rel: str, f: GitFile) -> None:
        org = self.org
        for i, pr in enumerate(f.pull_requests):
            # Each PR has a branch of its own, cut from main and merged into it (R7b).
            # Git can't hold both `a` and `a/b`, so neither main nor another branch may be a
            # prefix of it, nor it of them.
            where = (pr.repo, pr.branch)
            here = f"pull_requests[{i}].branch"
            if pr.branch == "main" or pr.branch.startswith("main/"):
                self.problem(rel, here, "a PR's branch can't be main or under it")
            elif (other := self.branches.get(where)) is not None:
                self.problem(rel, here, f"is also {other}'s branch")
            else:
                for (repo, branch), other in self.branches.items():
                    if repo == pr.repo and (
                        branch.startswith(pr.branch + "/") or pr.branch.startswith(branch + "/")
                    ):
                        self.problem(rel, here, f"clashes with {other}'s branch {branch!r}")
            self.branches[where] = f"{rel}: pull_requests[{i}]"
            last = None
            for j, c in enumerate(pr.comments):
                if last is not None and c.at < last:
                    self.problem(
                        rel,
                        f"pull_requests[{i}].comments[{j}].at",
                        "is before the comment above it",
                    )
                last = c.at
        for i, h in enumerate(f.repos):
            here = f"repos[{i}]"
            repo = org.repos.get(h.repo)
            if repo is None:
                self.problem(rel, f"{here}.repo", f"no repo {h.repo!r}")
                continue
            self.commits(rel, here, h.commits, org.members(repo.audience))
        for i, pr in enumerate(f.pull_requests):
            here = f"pull_requests[{i}]"
            repo = org.repos.get(pr.repo)
            if repo is None:
                self.problem(rel, f"{here}.repo", f"no repo {pr.repo!r}")
                continue
            aud = org.members(repo.audience)
            org.author(rel, here, pr.by, pr.at, aud)
            self.text(rel, f"{here}.title", pr.title, pr.at, aud)
            self.text(rel, f"{here}.body", pr.body, pr.at, aud)
            self.commits(rel, here, pr.commits, aud)
            for j, login in enumerate(pr.reviewers):
                org.author(
                    rel, f"{here}.reviewers[{j}]", login, pr.at, aud, field=None, hours=False
                )
                if login == pr.by:
                    self.problem(
                        rel, f"{here}.reviewers[{j}]", "an author can't review their own PR"
                    )
            for j, r in enumerate(pr.reviews):
                p = f"{here}.reviews[{j}]"
                org.author(rel, p, r.by, r.at, aud)
                if r.by == pr.by:
                    self.problem(rel, f"{p}.by", "an author can't review their own PR")
                self.after(rel, f"{p}.at", r.at, pr.at, "the PR was opened")
                self.text(rel, f"{p}.body", r.body, r.at, aud)
            for j, c in enumerate(pr.comments):
                p = f"{here}.comments[{j}]"
                org.author(rel, p, c.by, c.at, aud)
                self.after(rel, f"{p}.at", c.at, pr.at, "the PR was opened")
                self.text(rel, f"{p}.text", c.text, c.at, aud)
            if pr.closed_at is not None:
                latest = max([pr.at, *(r.at for r in pr.reviews), *(c.at for c in pr.commits)])
                self.after(rel, f"{here}.closed_at", pr.closed_at, latest, "its last activity")
            if pr.merged_by is not None and pr.closed_at is not None:
                org.author(rel, f"{here}.merged_by", pr.merged_by, pr.closed_at, aud, field=None)
                if pr.merged_by not in org.writers(repo):
                    self.problem(
                        rel,
                        f"{here}.merged_by",
                        f"{pr.merged_by} isn't in a team that writes to it",
                    )

    def commits(self, rel: str, here: str, commits: list[Any], aud: frozenset[str] | None) -> None:
        last = None
        for j, c in enumerate(commits):
            p = f"{here}.commits[{j}]"
            self.org.author(rel, p, c.by, c.at, aud)
            if last is not None and c.at < last:
                self.problem(rel, f"{p}.at", f"{show(c.at)} is before the commit above it")
            last = c.at
            self.text(rel, f"{p}.message", c.message, c.at, aud)
            for k, change in enumerate(c.files):
                if change.text is not None:
                    self.text(rel, f"{p}.files[{k}].text", change.text, c.at, aud)

    def check_tickets(self, rel: str, f: TicketFile) -> None:
        org = self.org
        for i, t in enumerate(f.tickets):
            here = f"tickets[{i}]"
            project = org.projects.get(t.project)
            if project is None:
                self.problem(rel, f"{here}.project", f"no project {t.project!r}")
                continue
            aud = org.ticket_audience(t)
            in_project = org.members(project.audience)
            org.author(rel, here, t.by, t.at, in_project)
            if t.audience == "private" and in_project is not None:
                # a private ticket's audience includes its assignees by definition, so check
                # them against the project: the tool makes each one a member of it
                named = [
                    (f"{here}.journal[{j}].assignee", e.assignee) for j, e in enumerate(t.journal)
                ]
                for path, who in [*named, (f"{here}.assignee", t.assignee)]:
                    if who is not None and who not in in_project:
                        self.problem(rel, path, f"{who} isn't in its project's audience")
            self.text(rel, f"{here}.subject", t.subject, t.at, aud)
            self.text(rel, f"{here}.description", t.description, t.at, aud)
            status, assignee, last = "new", None, t.at
            for j, e in enumerate(t.journal):
                p = f"{here}.journal[{j}]"
                org.author(rel, p, e.by, e.at, aud)
                self.after(rel, f"{p}.at", e.at, last, "the entry above it" if j else "filing")
                last = e.at
                self.text(rel, f"{p}.text", e.text, e.at, aud)
                if e.assignee is not None:
                    org.author(rel, f"{p}.assignee", e.assignee, e.at, aud, field=None, hours=False)
                    assignee = e.assignee
                status = e.status or status
            if t.assignee is not None:  # assigned still, at the ticket's last activity
                org.author(rel, f"{here}.assignee", t.assignee, last, aud, field=None, hours=False)
            if t.journal and status != t.status:
                self.problem(
                    rel, f"{here}.status", f"is {t.status!r}; the journal ends at {status!r}"
                )
            if assignee is not None and assignee != t.assignee:
                self.problem(rel, f"{here}.assignee", f"the journal last assigns {assignee!r}")
            for j, link in enumerate(t.links):
                path = f"{here}.links[{j}].to"
                target = self.content.get(link.to)
                if target is None or target.kind != "ticket":
                    self.problem(rel, path, f"no ticket {link.to!r}")
                    continue
                # The tracker keeps one relation per pair of tickets, never to itself, and
                # refuses a circle of blocks or precedes.
                pair = frozenset({t.key, link.to})
                if len(pair) == 1:
                    self.problem(rel, path, "a ticket can't link to itself")
                elif (other := self.relations.get(pair)) is not None:
                    self.problem(rel, path, f"these tickets are already linked ({other})")
                self.relations[pair] = f"{rel}: {path}"
                if link.kind in ("blocks", "precedes") and len(pair) == 2:
                    if self.before(link.to, t.key):
                        self.problem(rel, path, f"{link.kind} {link.to!r} makes a circle")
                    self.order.setdefault(t.key, set()).add(link.to)

    def before(self, start: str, goal: str) -> bool:
        """Whether ``start`` already comes before ``goal`` through blocks and precedes."""
        seen, todo = set(), [start]
        while todo:
            key = todo.pop()
            if key == goal:
                return True
            if key not in seen:
                seen.add(key)
                todo += self.order.get(key, ())
        return False

    def check_docs(self, rel: str, f: DocsFile) -> None:
        org = self.org
        for i, page in enumerate(f.pages):
            here = f"pages[{i}]"
            book = org.books.get(page.book)
            if book is None:
                self.problem(rel, f"{here}.book", f"no book {page.book!r}")
                continue
            # Links to a page use its title's slug, so two pages of a book can't share one,
            # and the title stays plain: the wiki's slugs differ from ours outside ASCII.
            if not page.title.isascii() or PLACEHOLDER.search(page.title) or not slug(page.title):
                self.problem(
                    rel,
                    f"{here}.title",
                    "a page title is plain ASCII, has a slug, and no placeholder",
                )
            where = (page.book, slug(page.title))
            if (other := self.slugs.get(where)) is not None:
                self.problem(rel, f"{here}.title", f"has the same slug as {other} in its book")
            self.slugs[where] = f"{rel}: {here}"
            aud = org.members(page.audience)
            org.audience(rel, f"{here}.audience", page.audience)
            self.within(rel, f"{here}.audience", aud, org.members(book.audience), "its book")
            self.text(rel, f"{here}.title", page.title, page.revisions[0].at, aud)
            last = None
            for j, r in enumerate(page.revisions):
                p = f"{here}.revisions[{j}]"
                org.author(rel, p, r.by, r.at, aud)
                if last is not None and r.at < last:
                    self.problem(rel, f"{p}.at", f"{show(r.at)} is before the revision above it")
                last = r.at
                self.text(rel, f"{p}.text", r.text, r.at, aud)
                self.text(rel, f"{p}.summary", r.summary, r.at, aud)

    # Shared rules

    def text(
        self,
        rel: str,
        path: str,
        text: str,
        at: int,
        aud: frozenset[str] | None,
        *,
        mentions: bool = False,
    ) -> None:
        """References resolve to something that existed then; canaries stay in restricted
        content; mentioned people exist."""
        for kind, value in PLACEHOLDER.findall(text):
            if kind == "date":
                if not DATE.match(value):
                    self.problem(rel, path, f"{{date:{value}}} isn't +<days>d or -<days>d")
                continue
            if kind != "ref":
                self.problem(rel, path, f"{{{kind}:…}} isn't a placeholder; use ref or date")
                continue
            target = self.content.get(value)
            if target is None:
                self.problem(rel, path, f"{{ref:{value}}} names no content")
            elif target.kind == "thread":
                # Chat assigns its IDs on import, so nothing can link a thread (R7): name it in
                # words, by its channel and day.
                self.problem(rel, path, f"{{ref:{value}}} links a thread; mention it in words")
            elif target.created > at:
                self.problem(
                    rel, path, f"{{ref:{value}}} is created at {show(target.created)}, after this"
                )
        if aud is None and (m := CANARY.search(text)):
            self.problem(rel, path, f"canary {m[0]} in public content")
        elif aud is not None:
            for canary in CANARY.findall(text):
                self.canaries.setdefault(canary, (rel, path))
        if mentions:
            for login in MENTION.findall(text):
                if login not in self.org.people:
                    self.problem(rel, path, f"mentions @{login}, who doesn't exist")
                elif self.kind in self.org.people[login].no_access:
                    self.problem(rel, path, f"mentions @{login}, who has no account in {self.kind}")

    def after(self, rel: str, path: str, at: int, earliest: int, what: str) -> None:
        if at < earliest:
            self.problem(rel, path, f"{show(at)} is before {what} ({show(earliest)})")

    def within(
        self,
        rel: str,
        path: str,
        aud: frozenset[str] | None,
        place: frozenset[str] | None,
        what: str,
    ) -> None:
        if place is not None and (aud is None or not aud <= place):
            self.problem(rel, path, f"is broader than {what}'s audience")

    # Storylines

    def check_storylines(
        self, storylines: list[tuple[str, Storyline]], with_content: set[str | None]
    ) -> set[str]:
        org = self.org
        keys: set[str] = set()
        listed: dict[str, str] = {}  # canary → the storyline file that lists it
        for rel, s in storylines:
            if s.key != Path(rel).stem:
                self.problem(rel, "key", f"is {s.key!r}; the file must be named {s.key}.yaml")
            keys.add(s.key)
            for i, login in enumerate(s.cast):
                org.person(rel, f"cast[{i}]", login)
            for kind, known in (
                ("channels", org.channels),
                ("repos", org.repos),
                ("projects", org.projects),
                ("books", org.books),
            ):
                for i, key in enumerate(getattr(s.places, kind)):
                    if key not in known:
                        self.problem(rel, f"places.{kind}[{i}]", f"no {kind[:-1]} {key!r}")
            last = None
            for i, beat in enumerate(s.timeline):
                if last is not None and beat.at < last:
                    self.problem(rel, f"timeline[{i}].at", "is before the beat above it")
                last = beat.at
            ids: set[str] = set()
            for i, fact in enumerate(s.facts):
                if fact.id in ids:
                    self.problem(rel, f"facts[{i}].id", f"{fact.id!r} is used twice")
                ids.add(fact.id)
                for j, src in enumerate(fact.sources):
                    target = self.content.get(src)
                    if target is None:
                        self.problem(rel, f"facts[{i}].sources[{j}]", f"no content {src!r}")
                    elif target.storyline not in (None, s.key):
                        self.problem(
                            rel,
                            f"facts[{i}].sources[{j}]",
                            f"{src!r} belongs to the storyline {target.storyline}",
                        )
            for i, r in enumerate(s.restricted):
                here = f"restricted[{i}]"
                org.audience(rel, f"{here}.audience", r.audience)
                if r.canary is not None:
                    if r.canary in listed:
                        self.problem(rel, f"{here}.canary", f"also listed in {listed[r.canary]}")
                    listed[r.canary] = rel
                if r.source is None:
                    if r.canary is not None and s.key in with_content:
                        self.problem(rel, f"{here}.source", "the storyline has content; name it")
                    continue
                target = self.content.get(r.source)
                if target is None:
                    self.problem(rel, f"{here}.source", f"no content {r.source!r}")
                elif target.audience != org.members(r.audience):
                    self.problem(rel, f"{here}.audience", "differs from its source's audience")
                elif r.canary is not None and r.canary not in self.source_text(target):
                    self.problem(rel, f"{here}.canary", f"{r.canary} isn't in its source")
        for canary, (rel, path) in sorted(self.canaries.items()):
            if canary not in listed:
                self.problem(rel, path, f"canary {canary} isn't listed in any storyline")
        return keys

    def check_codeowners(self, content: list[tuple[str, BaseModel]]) -> None:
        """Each repo's last CODEOWNERS on main says what places.yaml says."""
        org = self.org.company.domain.split(".")[0]
        latest: dict[str, tuple[int, str, str, str]] = {}  # repo → (at, text, file, path)
        for rel, parsed in content:
            if not isinstance(parsed, GitFile):
                continue
            on_main = [(h.repo, f"repos[{i}]", h.commits) for i, h in enumerate(parsed.repos)]
            on_main += [
                (pr.repo, f"pull_requests[{i}]", pr.commits)
                for i, pr in enumerate(parsed.pull_requests)
                if pr.state == "merged"
            ]
            landed = {
                f"pull_requests[{i}]": pr.closed_at
                for i, pr in enumerate(parsed.pull_requests)
                if pr.state == "merged" and pr.closed_at is not None
            }
            for repo, here, commits in on_main:
                for j, c in enumerate(commits):
                    for k, change in enumerate(c.files):
                        if change.path == "CODEOWNERS":  # the seed keeps it at the root
                            path = f"{here}.commits[{j}].files[{k}]"
                            at = landed.get(here, c.at)  # a merged PR's change lands at its merge
                            if repo not in latest or at >= latest[repo][0]:
                                latest[repo] = (at, change.text or "", rel, path)
        for repo, (_, text, rel, path) in latest.items():
            place = self.org.repos.get(repo)
            if place is None:
                continue
            found: dict[str, list[str]] = {}
            for line in text.splitlines():
                parts = line.split("#", 1)[0].split()
                if len(parts) < 2:
                    continue
                owners = [CODEOWNER.fullmatch(o) for o in parts[1:]]
                if not all(m and m[1] == org for m in owners):
                    self.problem(rel, path, f"owners must be teams, as @{org}/<team>")
                found[parts[0]] = [m[2] for m in owners if m]
            if found != place.codeowners:
                self.problem(rel, path, f"differs from places.yaml's codeowners for {repo}")

    def source_text(self, target: Content) -> str:
        raw = yaml.safe_load((self.root / target.file).read_text())
        node: Any = raw
        for part in re.findall(r"\w+|\[\d+\]", target.path):
            node = node[int(part[1:-1])] if part.startswith("[") else node[part]
        return "\n".join(text for _, text in _strings(node))

    def count(
        self,
        people: People,
        teams: Teams,
        places: Places,
        storylines: list[tuple[str, Storyline]],
        content: list[tuple[str, BaseModel]],
    ) -> None:
        c = self.report.counts
        c["people"] = sum(1 for p in people.people if p.left is None)
        c["teams"] = sum(1 for t in teams.teams if t.dissolved is None)
        c["places"] = sum(
            len(x) for x in (places.channels, places.repos, places.projects, places.books)
        )
        c["storylines"] = len(storylines)
        for _, parsed in content:
            if isinstance(parsed, ChatFile):
                c["threads"] = c.get("threads", 0) + len(parsed.threads)
                c["posts"] = c.get("posts", 0) + sum(len(t.posts) for t in parsed.threads)
            elif isinstance(parsed, GitFile):
                c["prs"] = c.get("prs", 0) + len(parsed.pull_requests)
            elif isinstance(parsed, TicketFile):
                c["tickets"] = c.get("tickets", 0) + len(parsed.tickets)
            elif isinstance(parsed, DocsFile):
                c["pages"] = c.get("pages", 0) + len(parsed.pages)


class _Org:
    """The company's people, teams and places, with the rules among them."""

    def __init__(
        self, checker: _Checker, company: Company, people: People, teams: Teams, places: Places
    ) -> None:
        self.c = checker
        self.company = company
        self.people = {p.login: p for p in people.people}
        self.teams = {t.key: t for t in teams.teams}
        self.channels = {x.key: x for x in places.channels}
        self.repos = {x.key: x for x in places.repos}
        self.projects = {x.key: x for x in places.projects}
        self.books = {x.key: x for x in places.books}
        self._people_list = people.people
        self._teams_list = teams.teams
        self._places = places

    def members(self, visibility: Visibility) -> frozenset[str] | None:
        if not isinstance(visibility, Audience):
            return None
        team_members = {p.login for p in self._people_list if p.team in visibility.teams}
        return frozenset(team_members | set(visibility.people))

    def ticket_audience(self, t: Ticket) -> frozenset[str] | None:
        """Who sees a ticket: its project's audience, or for a private one (Redmine's flag) the
        owner team, the author and whoever is assigned it."""
        project = self.projects.get(t.project)
        if project is None:
            return None
        if t.audience == "project":
            return self.members(project.audience)
        owners = {p.login for p in self._people_list if p.team == project.owner}
        assignees = {e.assignee for e in t.journal if e.assignee} | {t.assignee} - {None}
        return frozenset(owners | {t.by} | {a for a in assignees if a})

    def writers(self, repo: Repo) -> frozenset[str]:
        """Who may merge into a repo: its owner team and the teams in its CODEOWNERS."""
        teams = {repo.owner} | {t for owners in repo.codeowners.values() for t in owners}
        return frozenset(p.login for p in self._people_list if p.team in teams)

    def person(self, rel: str, path: str, login: str) -> bool:
        if login not in self.people:
            self.c.problem(rel, path, f"no person {login!r}")
            return False
        return True

    def author(
        self,
        rel: str,
        path: str,
        login: str,
        at: int,
        aud: frozenset[str] | None,
        *,
        field: str | None = "by",
        hours: bool = True,
    ) -> None:
        """``login`` exists, worked at the company at ``at``, and can see where they write; a
        time of day (not a bare date) falls in their working hours. ``field=None`` checks a
        person named at ``path`` itself, such as an assignee."""
        who, when = (f"{path}.{field}", f"{path}.at") if field else (path, path)
        if not self.person(rel, who, login):
            return
        p = self.people[login]
        if self.c.kind in p.no_access:
            self.c.problem(rel, who, f"{login} has no account in {self.c.kind}")
        if at < p.joined:
            self.c.problem(rel, when, f"{login} joined at {show(p.joined)}, after this")
        elif p.left is not None and at >= p.left + MINUTES_PER_DAY:
            self.c.problem(rel, when, f"{login} left at {show(p.left)}, before this")
        if aud is not None and login not in aud:
            self.c.problem(rel, who, f"{login} isn't in this place's audience")
        if hours and at % MINUTES_PER_DAY and not _at_work(at, p.tz):
            if not _at_work(at, p.tz, weekends=True):
                self.c.problem(
                    rel, when, f"{show(at)} UTC is outside {login}'s working hours ({p.tz})"
                )
            else:
                self.c.problem(rel, when, f"{show(at)} UTC falls on a weekend for {login}")

    def audience(self, rel: str, path: str, visibility: Visibility) -> None:
        if not isinstance(visibility, Audience):
            return
        for i, team in enumerate(visibility.teams):
            if team not in self.teams:
                self.c.problem(rel, f"{path}.teams[{i}]", f"no team {team!r}")
            elif self.teams[team].dissolved is not None:
                self.c.problem(rel, f"{path}.teams[{i}]", f"{team} is dissolved")
        for i, login in enumerate(visibility.people):
            if self.person(rel, f"{path}.people[{i}]", login) and self.people[login].left:
                self.c.problem(rel, f"{path}.people[{i}]", f"{login} has left")

    def check(self) -> None:
        c, company = self.c, self.company
        if not company.domain.endswith(".example"):
            self.c.problem("company.yaml", "domain", "must be an .example domain")
        for kind, items in (("organizations", company.organizations), ("offices", company.offices)):
            _unique(c, "company.yaml", kind, [x.key for x in items])
        for i, org in enumerate(company.organizations):
            if not org.domain.endswith(".example"):
                c.problem("company.yaml", f"organizations[{i}].domain", "must be .example")
        for i, office in enumerate(company.offices):
            _tz(c, "company.yaml", f"offices[{i}].tz", office.tz)

        _unique(c, "people.yaml", "people", [p.login for p in self._people_list], field="login")
        domain = company.domain
        for kind in ("git", "tickets", "docs"):  # each tool's accounts are its own (R11)
            have = [p for p in self._people_list if kind not in p.no_access]
            logins = [
                (p.accounts[kind].login if kind in p.accounts else None) or p.login for p in have
            ]
            emails = [
                (p.accounts[kind].email if kind in p.accounts else None) or f"{p.login}@{domain}"
                for p in have
            ]
            for what, values in (("login", logins), ("email", emails)):
                if dupes := sorted({v for v in values if values.count(v) > 1}):
                    c.problem("people.yaml", "people", f"{kind} {what}s used twice: {dupes}")
        for i, p in enumerate(self._people_list):
            here = f"people[{i}]"
            _tz(c, "people.yaml", f"{here}.tz", p.tz)
            for kind, account in p.accounts.items():
                # Content names people by their own logins, so a tool login can't be someone
                # else's own one: in that tool's view it would name two people.
                if account.login in self.people and account.login != p.login:
                    c.problem(
                        "people.yaml",
                        f"{here}.accounts.{kind}.login",
                        f"is {account.login}'s login",
                    )
                if kind in p.no_access:
                    c.problem(
                        "people.yaml", f"{here}.accounts.{kind}", "they have no account there"
                    )
                if account.email is not None and not account.email.endswith(".example"):
                    c.problem("people.yaml", f"{here}.accounts.{kind}.email", "must be .example")
            team = self.teams.get(p.team)
            if team is None:
                c.problem("people.yaml", f"{here}.team", f"no team {p.team!r}")
            elif team.dissolved is not None and p.left is None:
                c.problem("people.yaml", f"{here}.team", f"{p.team} is dissolved; move them")
            if p.joined < company.founded:
                c.problem("people.yaml", f"{here}.joined", "is before the company was founded")
            if p.left is not None and p.left < p.joined:
                c.problem("people.yaml", f"{here}.left", "is before they joined")
            if p.manager is not None:
                boss = self.people.get(p.manager)
                if boss is None:
                    c.problem("people.yaml", f"{here}.manager", f"no person {p.manager!r}")
                elif p.manager == p.login:
                    c.problem("people.yaml", f"{here}.manager", "manages themselves")
                elif p.left is None and boss.left is not None:
                    c.problem("people.yaml", f"{here}.manager", f"{p.manager} has left")
            chain, boss_login = [p.login], p.manager
            while boss_login is not None and boss_login in self.people:
                if boss_login in chain:
                    if boss_login == p.login and len(chain) > 1:
                        cycle = " → ".join([*chain, boss_login])
                        c.problem("people.yaml", f"{here}.manager", f"a manager cycle: {cycle}")
                    break
                chain.append(boss_login)
                boss_login = self.people[boss_login].manager

        _unique(c, "teams.yaml", "teams", [t.key for t in self._teams_list])
        for i, t in enumerate(self._teams_list):
            lead = self.people.get(t.lead)
            if lead is None:
                c.problem("teams.yaml", f"teams[{i}].lead", f"no person {t.lead!r}")
            elif lead.team != t.key:
                c.problem("teams.yaml", f"teams[{i}].lead", f"{t.lead} isn't in this team")
            elif t.dissolved is None and lead.left is not None:
                c.problem("teams.yaml", f"teams[{i}].lead", f"{t.lead} has left")

        places = self._places
        for kind in ("channels", "repos", "projects", "books"):
            items = getattr(places, kind)
            _unique(c, "places.yaml", kind, [x.key for x in items])
            for i, x in enumerate(items):
                if x.owner not in self.teams:
                    c.problem("places.yaml", f"{kind}[{i}].owner", f"no team {x.owner!r}")
                elif self.teams[x.owner].dissolved is not None:
                    c.problem("places.yaml", f"{kind}[{i}].owner", f"{x.owner} is dissolved")
                self.audience("places.yaml", f"{kind}[{i}].audience", x.audience)
                restricted = isinstance(x.audience, Audience)
                if kind in ("repos", "projects") and restricted and x.owner not in x.audience.teams:
                    # the owner team writes there, so it must be one of the readers
                    c.problem(
                        "places.yaml", f"{kind}[{i}].owner", f"{x.owner} isn't in its audience"
                    )
                if isinstance(x.audience, Audience):
                    for j, login in enumerate(x.audience.people):
                        who = self.people.get(login)
                        if who is not None and PLACE_TYPES[kind] in who.no_access:
                            c.problem(
                                "places.yaml",
                                f"{kind}[{i}].audience.people[{j}]",
                                f"{login} has no account in {PLACE_TYPES[kind]}",
                            )
        for i, repo in enumerate(places.repos):
            for pattern, owners in repo.codeowners.items():
                for j, team in enumerate(owners):
                    path = f"repos[{i}].codeowners[{pattern!r}][{j}]"
                    if team not in self.teams:
                        c.problem("places.yaml", path, f"no team {team!r}")
                    elif self.teams[team].dissolved is not None:
                        c.problem("places.yaml", path, f"{team} is dissolved")
                    elif isinstance(repo.audience, Audience) and team not in repo.audience.teams:
                        # code owners write to the repo, so they'd see a restricted one
                        c.problem("places.yaml", path, f"{team} isn't in the repo's audience")


def _unique(c: _Checker, rel: str, kind: str, keys: list[str], *, field: str = "key") -> None:
    seen: set[str] = set()
    for i, key in enumerate(keys):
        if key in seen:
            c.problem(rel, f"{kind}[{i}].{field}", f"{key!r} is used twice")
        seen.add(key)


def _tz(c: _Checker, rel: str, path: str, tz: str) -> None:
    try:
        ZoneInfo(tz)
    except ZoneInfoNotFoundError, ValueError:
        c.problem(rel, path, f"{tz!r} isn't a time zone")


@cache
def _offsets(tz: str) -> tuple[int, ...]:
    """The zone's UTC offsets in minutes, winter and summer (the seed day's date isn't known)."""
    zone = ZoneInfo(tz)
    out = set()
    for month in (1, 7):
        delta = datetime(2026, month, 15, 12, tzinfo=zone).utcoffset()
        out.add(int(delta.total_seconds() // 60) if delta is not None else 0)
    return tuple(sorted(out))


def _at_work(at: int, tz: str, *, weekends: bool = False) -> bool:
    """Whether ``at`` falls in the person's working hours, on a weekday unless ``weekends``,
    with either of the zone's offsets (winter or summer) for both. The seed day is a Monday
    (R6c), so an offset's weekday is fixed: day 0 is a Monday."""
    try:
        offsets = _offsets(tz)
    except ZoneInfoNotFoundError, ValueError:
        return True  # people.yaml reports the zone
    start, end = WORKDAY
    return any(
        start <= (at + off) % MINUTES_PER_DAY < end
        and (weekends or ((at + off) // MINUTES_PER_DAY) % 7 < 5)
        for off in offsets
    )


def _denylist(path: Path) -> re.Pattern[str] | None:
    """Terms match in any case, except one written ``=Term``, which matches only as written:
    for brands that are also ordinary words, so "=Visa" doesn't catch a work visa."""
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return None
    terms = [line.split("#", 1)[0].strip() for line in lines]
    terms = [t for t in terms if t]
    if not terms:
        return None
    parts = [
        re.escape(t[1:]) if t.startswith("=") else f"(?i:{re.escape(t)})"
        for t in sorted(terms, key=len, reverse=True)
    ]
    return re.compile(rf"(?<!\w)(?:{'|'.join(parts)})(?!\w)")


def _strings(node: Any, path: str = "") -> Iterator[tuple[str, str]]:
    """Every string in a parsed YAML tree, with its path; keys of mappings included."""
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for k, v in node.items():
            sub = f"{path}.{k}" if path else str(k)
            if isinstance(k, str):
                yield sub, k
            yield from _strings(v, sub)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _strings(v, f"{path}[{i}]")


def _loc(loc: tuple[int | str, ...]) -> str:
    out = ""
    for part in loc:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out += f".{part}" if out else part
    return out
