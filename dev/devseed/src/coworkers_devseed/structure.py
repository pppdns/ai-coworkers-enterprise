"""The company's structure as the tools need it (R6c): people, teams, places and who is in each.

Pure: it reads the seed's files, refuses a seed ``check`` doesn't pass, and applies the
membership rules decided with the user on 2026-11-30 (``docs/MILESTONES.md``, R6):
- **Restricted places** get exactly their audience. Public places are open to everyone.
- **Chat:** every current person is in every public channel, except a team's channel
  ``team-<key>``, which has its team; whoever posts in a channel's content joins it.
- **Git:** the owner team and the CODEOWNERS teams write; a restricted repo's audience reads.
- **Tickets:** the owner team develops; a restricted project's audience reports; a ticket's
  assignees from outside the owner team get the assignee role.
- **Docs:** everyone edits public books; each restricted book or page gets a role holding its
  audience (``audience-book-<key>``, ``audience-page-<key>``).
- **People who left** have accounts (their old work is authored by them) but no memberships;
  ``no_access`` people have no account in that tool. Dissolved teams aren't made.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import yaml
from pydantic import BaseModel

from coworkers_devseed.check import check
from coworkers_devseed.model import (
    CONTENT_KINDS,
    Audience,
    ChatFile,
    Company,
    DocsFile,
    People,
    Places,
    Teams,
    TicketFile,
    Visibility,
)


class StructureError(Exception):
    pass


@dataclass(frozen=True)
class Person:
    login: str
    name: str
    email: str
    title: str
    team: str
    tz: str
    active: bool  # False: they left; the account exists, deactivated where the tool can
    no_access: frozenset[str]  # connector types they have no account in
    # Connector type → (login, email) of their account there, where either isn't the person's
    # own (R11). Keyed as a tuple of pairs so the person stays hashable and stable.
    accounts: tuple[tuple[str, tuple[str, str]], ...] = ()

    def login_in(self, kind: str) -> str:
        return dict(self.accounts).get(kind, (self.login, self.email))[0]

    def email_in(self, kind: str) -> str:
        return dict(self.accounts).get(kind, (self.login, self.email))[1]

    @property
    def first(self) -> str:
        return self.name.split(" ", 1)[0]

    @property
    def last(self) -> str:
        return self.name.split(" ", 1)[-1]


@dataclass(frozen=True)
class Team:
    key: str
    name: str
    purpose: str
    members: frozenset[str]  # current people


@dataclass(frozen=True)
class Channel:
    key: str
    name: str
    purpose: str
    private: bool
    members: frozenset[str]
    bots: frozenset[str] = frozenset()  # the platform's bots a restricted channel keeps


@dataclass(frozen=True)
class Repo:
    key: str
    description: str
    private: bool
    writers: frozenset[str]  # teams: the owner and the CODEOWNERS teams
    readers: frozenset[str]  # people outside those teams who may read a restricted repo


@dataclass(frozen=True)
class Project:
    key: str
    name: str
    owner: str
    private: bool
    reporter_teams: frozenset[str]  # a restricted project's audience teams besides the owner
    reporters: frozenset[str]  # its audience people outside those teams
    assignees: frozenset[str]  # people assigned its tickets, outside the owner team


@dataclass(frozen=True)
class Book:
    key: str
    name: str
    description: str
    role: str | None  # the audience role of a restricted book


@dataclass(frozen=True)
class Role:
    """A docs role holding one restricted audience."""

    name: str
    members: frozenset[str]


@dataclass(frozen=True)
class Structure:
    org: str  # the company's key in the tools: the Mattermost team, the Gitea organization
    company: str
    domain: str
    people: tuple[Person, ...]
    teams: tuple[Team, ...]
    channels: tuple[Channel, ...]
    repos: tuple[Repo, ...]
    projects: tuple[Project, ...]
    books: tuple[Book, ...]
    roles: tuple[Role, ...]
    # In a tool's view (``for_tool``): each person's own login → their login in that tool.
    renames: Mapping[str, str] = field(default_factory=dict)

    def for_tool(self, kind: str) -> Structure:
        """The structure as a tool of this connector type holds it (R11): everyone by their
        login and email there, in every membership too. Content still names people by their own
        logins, so a writer maps those with ``login``."""
        renames = {p.login: p.login_in(kind) for p in self.people if p.login_in(kind) != p.login}

        def ren(logins: frozenset[str]) -> frozenset[str]:
            return frozenset(renames.get(x, x) for x in logins)

        return replace(
            self,
            people=tuple(
                replace(p, login=p.login_in(kind), email=p.email_in(kind), accounts=())
                for p in self.people
            ),
            teams=tuple(replace(t, members=ren(t.members)) for t in self.teams),
            channels=tuple(replace(c, members=ren(c.members)) for c in self.channels),
            repos=tuple(replace(r, readers=ren(r.readers)) for r in self.repos),
            projects=tuple(
                replace(p, reporters=ren(p.reporters), assignees=ren(p.assignees))
                for p in self.projects
            ),
            roles=tuple(replace(r, members=ren(r.members)) for r in self.roles),
            renames=renames,
        )

    def login(self, own: str) -> str:
        """A person's login in this view's tool, from their own login (as content names them)."""
        return self.renames.get(own, own)

    def accounts(self, kind: str) -> tuple[Person, ...]:
        """Everyone with an account in a tool of this connector type, people who left included."""
        return tuple(p for p in self.people if kind not in p.no_access)

    def person(self, login: str) -> Person:
        """A person by their own login, or in a tool's view by their login there too."""
        login = self.login(login)
        return next(p for p in self.people if p.login == login)

    def canonical(self) -> bytes:
        """The structure as stable bytes, for the snapshot hash: content edits that change no
        member keep the structure's snapshot."""

        def plain(x: object) -> object:
            if isinstance(x, frozenset):
                return sorted(x)
            if isinstance(x, tuple):
                return [plain(i) for i in x]
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            return x

        return json.dumps(plain(asdict(self)), sort_keys=True).encode()


def _read[M: BaseModel](path: Path, model: type[M]) -> M:
    return model.model_validate(yaml.safe_load(path.read_text()))


def load(seed_dir: Path) -> Structure:
    """The structure of the seed in ``seed_dir``; ``StructureError`` if ``check`` finds problems."""
    report = check(seed_dir)
    if report.problems:
        shown = "; ".join(str(p) for p in report.problems[:3])
        raise StructureError(f"the seed has {len(report.problems)} problem(s): {shown}")
    company = _read(seed_dir / "company.yaml", Company)
    people = _read(seed_dir / "people.yaml", People).people
    teams = [t for t in _read(seed_dir / "teams.yaml", Teams).teams if t.dissolved is None]
    places = _read(seed_dir / "places.yaml", Places)
    content = [
        _read(path, model)
        for kind, model in CONTENT_KINDS.items()
        for path in sorted((seed_dir / "content" / kind).glob("*.yaml"))
    ]

    active = {p.login for p in people if p.left is None}
    can = {kind: {p.login for p in people if kind not in p.no_access} for kind in CONTENT_KINDS}
    team_of = {p.login: p.team for p in people}

    def members(teams_: set[str] | frozenset[str]) -> set[str]:
        return {login for login in active if team_of[login] in teams_}

    def audience(v: Visibility) -> set[str] | None:
        if not isinstance(v, Audience):
            return None
        return (members(set(v.teams)) | set(v.people)) & active

    posters: dict[str, set[str]] = {}
    assignees: dict[str, set[str]] = {}
    narrower_pages: list[tuple[str, Audience]] = []
    for f in content:
        if isinstance(f, ChatFile):
            for t in f.threads:
                if t.channel is not None:
                    posters.setdefault(t.channel, set()).update(p.by for p in t.posts)
        elif isinstance(f, TicketFile):
            for ticket in f.tickets:
                named = {e.assignee for e in ticket.journal} | {ticket.assignee}
                assignees.setdefault(ticket.project, set()).update(a for a in named if a)
        elif isinstance(f, DocsFile):
            narrower_pages += [
                (p.key, p.audience) for p in f.pages if isinstance(p.audience, Audience)
            ]

    channels = []
    for c in places.channels:
        aud = audience(c.audience)
        if aud is not None:
            who = aud
        elif c.key == f"team-{c.owner}":
            who = members({c.owner}) | (posters.get(c.key, set()) & active)
        else:
            who = set(active)
        channels.append(
            Channel(
                c.key,
                c.name,
                c.purpose,
                aud is not None,
                frozenset(who & can["chat"]),
                frozenset(c.bots),
            )
        )

    repos = []
    for r in places.repos:
        writers = {r.owner} | {t for owners in r.codeowners.values() for t in owners}
        aud = audience(r.audience)
        readers = (aud - members(writers)) & can["git"] if aud is not None else set()
        repos.append(
            Repo(r.key, r.description, aud is not None, frozenset(writers), frozenset(readers))
        )

    projects = []
    for p in places.projects:
        aud = p.audience
        restricted = isinstance(aud, Audience)
        report_teams = set(aud.teams) - {p.owner} if isinstance(aud, Audience) else set()
        reporters = (
            set(aud.people) - members(report_teams | {p.owner})
            if isinstance(aud, Audience)
            else set()
        )
        outside = (assignees.get(p.key, set()) & active) - members({p.owner})
        projects.append(
            Project(
                p.key,
                p.name,
                p.owner,
                restricted,
                frozenset(report_teams),
                frozenset(reporters & active & can["tickets"]),
                frozenset(outside & can["tickets"]),
            )
        )

    team_names = {t.key: t.name for t in teams}
    roles: list[Role] = []
    books = []
    for b in places.books:
        aud = audience(b.audience)
        role = f"audience-book-{b.key}" if aud is not None else None
        if role is not None and aud is not None:
            roles.append(Role(role, frozenset(aud & can["docs"])))
        about = f"Owned by {team_names.get(b.owner, b.owner)}."
        books.append(Book(b.key, b.name, about, role))
    for key, aud in narrower_pages:
        roles.append(
            Role(f"audience-page-{key}", frozenset((audience(aud) or set()) & can["docs"]))
        )

    return Structure(
        org=company.domain.split(".")[0],
        company=company.name,
        domain=company.domain,
        people=tuple(
            Person(
                p.login,
                p.name,
                f"{p.login}@{company.domain}",
                p.title,
                p.team,
                p.tz,
                p.left is None,
                frozenset(p.no_access),
                tuple(
                    (kind, (a.login or p.login, a.email or f"{p.login}@{company.domain}"))
                    for kind, a in sorted(p.accounts.items())
                ),
            )
            for p in people
        ),
        teams=tuple(Team(t.key, t.name, t.purpose, frozenset(members({t.key}))) for t in teams),
        channels=tuple(channels),
        repos=tuple(repos),
        projects=tuple(projects),
        books=tuple(books),
        roles=tuple(roles),
    )
