"""The seed's content as the tools need it (R7): the seed day, the link plan and rendered text.

Pure, like ``structure``: it reads the checked seed and decides everything offline, so each
connector's content can be written alone and its snapshot keyed by what it writes.

- **The seed day** is the Monday of the week the seeder runs, 00:00 UTC (R6). Offsets in the
  files are minutes from it.
- **The link plan** (R7, decided with the user on 2026-12-01): ``{ref:}`` names a ticket, a PR
  or a page, never a chat thread, and each gets its identity from the files alone. Tickets are
  numbered in creation order across every project (the tracker numbers them globally, from 1 on
  an empty one), PRs per repo in creation order, and pages by their book's and title's slugs.
- **Rendering:** inside the tool that holds the target, its native form (``#12`` for a ticket or
  a PR of the same repo, ``org/repo#12`` for another repo's); anywhere else, the target's URL as
  people paste it, in the shape its tool's entry in ``stack.TOOLS`` gives. ``{date:-21d}``
  renders as an ISO date.
- **Which tool holds a target:** the type's primary tool (``TOOL_OF_TYPE``), except for text a
  writer renders for a tool of the same type: a second docs tool's pages link to its own pages
  (R13). Text in other types still links the primary tool's.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import yaml
from pydantic import BaseModel

from coworkers_devseed import stack
from coworkers_devseed.model import (
    CONTENT_KINDS,
    ChatFile,
    DocsFile,
    GitFile,
    Places,
    PullRequest,
    Strict,
    Ticket,
    TicketFile,
)

PLACEHOLDER = re.compile(r"\{(ref|date):([^\s}]+)\}")
DATE = re.compile(r"^([+-])(\d+)d$")
# Each connector type's primary tool: the one links from other types point at. Evals run with
# these unless they swap one (scripts/eval --swap).
TOOL_OF_TYPE = {"chat": "mattermost", "git": "gitea", "tickets": "redmine", "docs": "bookstack"}


def seed_day(today: date | None = None) -> datetime:
    """The Monday of ``today``'s week (UTC), at 00:00 UTC."""
    today = today or datetime.now(UTC).date()
    monday = today - timedelta(days=today.weekday())
    return datetime(monday.year, monday.month, monday.day, tzinfo=UTC)


def at(day: datetime, offset: int) -> datetime:
    """The moment ``offset`` minutes from the seed day."""
    return day + timedelta(minutes=offset)


def ms(day: datetime, offset: int) -> int:
    """The same, as milliseconds since the epoch."""
    return int(at(day, offset).timestamp() * 1000)


def slug(text: str) -> str:
    """The wiki's slug for a name: Laravel's ``Str::slug`` (ASCII, lower case, ``@`` as ``at``,
    punctuation dropped, runs of spaces and dashes as one dash)."""
    ascii_ = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    s = ascii_.replace("_", "-").replace("@", "-at-").lower()
    s = re.sub(r"[^-\w\s]+", "", s)
    s = re.sub(r"[-\s_]+", "-", s)
    return s.strip("-")


@dataclass(frozen=True)
class Target:
    kind: str  # ticket, pr or page
    tool_type: str  # tickets, git or docs
    number: int = 0  # a ticket's or a PR's number
    repo: str = ""  # a PR's repo
    book: str = ""  # a page's book slug
    page: str = ""  # a page's slug
    title: str = ""  # what the tool shows as its subject or title


@dataclass(frozen=True)
class Content:
    """Every content file, parsed, and what the tools need to write it."""

    org: str
    day: datetime
    places: Places
    chat: tuple[ChatFile, ...]
    git: tuple[GitFile, ...]
    tickets: tuple[TicketFile, ...]
    docs: tuple[DocsFile, ...]
    links: dict[str, Target] = field(default_factory=dict)

    def all_tickets(self) -> list[Ticket]:
        """Every ticket in the order the tracker numbers them."""
        found = [
            (t.at, i, j, t) for i, f in enumerate(self.tickets) for j, t in enumerate(f.tickets)
        ]
        return [t for *_, t in sorted(found, key=lambda x: x[:3])]

    def prs(self, repo: str) -> list[PullRequest]:
        """A repo's PRs in the order the tool numbers them."""
        found = [
            (pr.at, i, j, pr)
            for i, f in enumerate(self.git)
            for j, pr in enumerate(f.pull_requests)
            if pr.repo == repo
        ]
        return [pr for *_, pr in sorted(found, key=lambda x: x[:3])]

    def render(
        self,
        text: str,
        tool_type: str,
        urls: dict[str, str],
        *,
        repo: str = "",
        tool: str | None = None,
    ) -> str:
        """``text`` with its placeholders filled in, as written in ``tool`` (the type's primary
        tool unless named), a tool of ``tool_type``, inside ``repo`` for git. ``urls`` maps
        each tool's connector name to its URL."""

        def one(m: re.Match[str]) -> str:
            kind, value = m[1], m[2]
            if kind == "date":
                d = DATE.match(value)
                if d is None:
                    raise ValueError(f"bad date placeholder {m[0]!r}")
                days = int(d[2]) * (1 if d[1] == "+" else -1)
                return (self.day + timedelta(days=days)).date().isoformat()
            t = self.links.get(value)
            if t is None:
                raise ValueError(f"{m[0]} names nothing a link can point at")
            owner = tool if tool and t.tool_type == tool_type else TOOL_OF_TYPE[t.tool_type]
            return self._link(t, tool_type, owner, urls, repo)

        return PLACEHOLDER.sub(one, text)

    def _link(self, t: Target, tool_type: str, owner: str, urls: dict[str, str], repo: str) -> str:
        if t.kind == "ticket" and tool_type == "tickets":
            return f"#{t.number}"
        if t.kind == "pr" and tool_type == "git":
            return f"#{t.number}" if t.repo == repo else f"{self.org}/{t.repo}#{t.number}"
        shape = getattr(stack.TOOLS[owner].links, t.kind)
        if shape is None:
            raise ValueError(f"{owner} has no link shape for a {t.kind}")
        url = shape.format(
            base=urls[owner].rstrip("/"),
            org=self.org,
            repo=t.repo,
            number=t.number,
            book=t.book,
            page=t.page,
        )
        return f"<{url}>" if t.kind == "page" and tool_type == "docs" else url


def _read[M: BaseModel](path: Path, model: type[M]) -> M:
    return model.model_validate(yaml.safe_load(path.read_text()))


def plan(
    places: Places,
    tickets: tuple[TicketFile, ...],
    git: tuple[GitFile, ...],
    docs: tuple[DocsFile, ...],
) -> dict[str, Target]:
    """Each linkable object's identity in its tool, decided from the files alone."""
    links: dict[str, Target] = {}
    stub = Content("", datetime.now(UTC), places, (), git, tickets, ())
    for n, t in enumerate(stub.all_tickets(), start=1):
        links[t.key] = Target("ticket", "tickets", number=n, title=t.subject)
    for repo in places.repos:
        for n, pr in enumerate(stub.prs(repo.key), start=1):
            links[pr.key] = Target("pr", "git", number=n, repo=repo.key, title=pr.title)
    books = {b.key: slug(b.name) for b in places.books}
    for f in docs:
        for p in f.pages:
            links[p.key] = Target(
                "page", "docs", book=books.get(p.book, p.book), page=slug(p.title), title=p.title
            )
    return links


def load(seed_dir: Path, org: str, day: datetime | None = None) -> Content:
    """The content of a seed that ``structure.load`` has checked already."""
    places = _read(seed_dir / "places.yaml", Places)
    files: dict[str, list[Strict]] = {kind: [] for kind in CONTENT_KINDS}
    for kind, model in CONTENT_KINDS.items():
        for path in sorted((seed_dir / "content" / kind).glob("*.yaml")):
            files[kind].append(_read(path, model))
    chat = tuple(f for f in files["chat"] if isinstance(f, ChatFile))
    git = tuple(f for f in files["git"] if isinstance(f, GitFile))
    tickets = tuple(f for f in files["tickets"] if isinstance(f, TicketFile))
    docs = tuple(f for f in files["docs"] if isinstance(f, DocsFile))
    return Content(
        org,
        day or seed_day(),
        places,
        chat,
        git,
        tickets,
        docs,
        plan(places, tickets, git, docs),
    )


def canonical(value: object) -> bytes:
    """Stable bytes for a payload a content seeder builds, for its snapshot's hash."""
    return json.dumps(value, sort_keys=True, default=str).encode()
