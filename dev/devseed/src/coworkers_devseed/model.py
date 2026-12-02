"""The seed's file formats (R5): one model per file kind in ``dev/seed/``.

Only the shape lives here; the rules across files (references, audiences, dates) are in
``check``. The format is described for people in ``dev/seed/README.md``.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

MINUTES_PER_DAY = 24 * 60
_OFFSET = re.compile(r"^-(\d+)d(?: ([01]\d|2[0-3]):([0-5]\d))?$")


def _offset(value: object) -> int:
    """``"-12d"`` or ``"-12d 09:30"`` (UTC) → minutes from the seed day's midnight UTC."""
    m = _OFFSET.match(value) if isinstance(value, str) else None  # a bare number is a typo
    if m is None:
        raise ValueError('a date is "-<days>d" or "-<days>d HH:MM" (UTC), never in the future')
    days, hours, minutes = int(m[1]), int(m[2] or 0), int(m[3] or 0)
    if days == 0:
        raise ValueError("-0d is the seed day itself, which may still be ahead; use -1d or earlier")
    return -days * MINUTES_PER_DAY + hours * 60 + minutes


def show(minutes: int) -> str:
    """Minutes from the seed day back to the file's notation."""
    days, rest = divmod(minutes, MINUTES_PER_DAY)
    return f"-{-days}d {rest // 60:02}:{rest % 60:02}" if rest else f"-{-days}d"


Offset = Annotated[int, BeforeValidator(_offset)]
Login = Annotated[str, Field(pattern=r"^[a-z]+(\.[a-z]+)+$")]
Key = Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
Canary = Annotated[str, Field(pattern=r"^CANARY-[A-Z0-9]+(-[A-Z0-9]+)*$")]
ConnectorType = Literal["chat", "git", "tickets", "docs"]
AgentName = Literal["help-bot", "triage-bot", "deal-bot", "support-bot", "standup-bot"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Audience(Strict):
    """Who can see a restricted place or object: these teams' members and these people."""

    teams: list[Key] = []
    people: list[Login] = []

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if not self.teams and not self.people:
            raise ValueError("an audience names at least one team or person; or use `public`")
        return self


Visibility = Literal["public"] | Audience


# company.yaml


class Region(Strict):
    key: Key
    name: str
    since: Offset


class Product(Strict):
    name: str
    summary: str
    regions: list[Region]


class Office(Strict):
    key: Key
    city: str
    tz: str


class Contact(Strict):
    name: str
    title: str | None = None
    email: str


class Organization(Strict):
    key: Key
    name: str
    kind: Literal["customer", "prospect", "partner", "vendor"]
    domain: str
    plan: Literal["growth", "enterprise"] | None = None
    since: Offset | None = None
    about: str
    contacts: list[Contact] = []


class Company(Strict):
    version: Literal[1]
    name: str
    domain: str
    founded: Offset
    product: Product
    offices: list[Office]
    organizations: list[Organization]


# people.yaml and teams.yaml


# A person's own account in one tool type, where it isn't their login and email (R11): the
# platform finds it by email, or by its ACCOUNTS override when the email differs too.
ToolLogin = Annotated[str, Field(pattern=r"^[a-z][a-z0-9._-]{1,38}$")]


class Account(Strict):
    login: ToolLogin | None = None
    email: str | None = None


class Person(Strict):
    login: Login
    name: str
    title: str
    team: Key
    manager: Login | None = None
    tz: str
    joined: Offset
    left: Offset | None = None
    voice: str
    no_access: list[ConnectorType] = []  # tools they have no account in (R6c)
    # Tool types where their account has another login or email (R11); never chat, whose login
    # is the person's own.
    accounts: dict[Literal["git", "tickets", "docs"], Account] = {}


class People(Strict):
    version: Literal[1]
    people: list[Person]


class Team(Strict):
    key: Key
    name: str
    department: str
    lead: Login
    purpose: str
    dissolved: Offset | None = None


class Teams(Strict):
    version: Literal[1]
    teams: list[Team]


# places.yaml


class Channel(Strict):
    key: Key
    name: str
    owner: Key
    purpose: str
    audience: Visibility = "public"
    # The platform's bots a restricted channel has besides its audience, which the platform adds
    # itself (its chat connector's BOT_CHANNELS): the seed leaves them there and no other bot.
    bots: list[Annotated[str, Field(pattern=r"^[a-z][a-z0-9._-]{2,21}$")]] = []

    @model_validator(mode="after")
    def _bots_only_where_restricted(self) -> Self:
        if self.bots and self.audience == "public":
            raise ValueError(f"{self.key}: bots are named only for a restricted channel")
        return self


class Repo(Strict):
    key: Key
    owner: Key
    description: str
    codeowners: dict[str, list[Key]]
    audience: Visibility = "public"


class Project(Strict):
    key: Key
    name: str
    owner: Key
    audience: Visibility = "public"


class Book(Strict):
    key: Key
    name: str
    owner: Key
    audience: Visibility = "public"


class Places(Strict):
    version: Literal[1]
    channels: list[Channel]
    repos: list[Repo]
    projects: list[Project]
    books: list[Book]


# storylines/<key>.yaml


class PlaceRefs(Strict):
    channels: list[Key] = []
    repos: list[Key] = []
    projects: list[Key] = []
    books: list[Key] = []


class Beat(Strict):
    at: Offset
    what: str


class Fact(Strict):
    """Something evals will check. ``sources`` are the content objects that state it."""

    id: Key
    text: str
    sources: list[Key] = []


class Restricted(Strict):
    """A restricted part of the story: who may see it, and the canary that proves a leak."""

    what: str
    audience: Audience
    source: Key | None = None
    canary: Canary | None = None


class Storyline(Strict):
    version: Literal[1]
    key: Key
    title: str
    agents: list[AgentName] = Field(min_length=1)
    use_cases: list[Annotated[str, Field(pattern=r"^UC\d+$")]] = Field(min_length=1)
    summary: str
    cast: list[Login]
    places: PlaceRefs
    timeline: list[Beat] = Field(min_length=1)
    facts: list[Fact] = Field(min_length=1)
    restricted: list[Restricted] = []


# content/chat/*.yaml


class Reaction(Strict):
    by: Login
    emoji: str


class Post(Strict):
    by: Login
    at: Offset
    text: str
    reactions: list[Reaction] = []


class Thread(Strict):
    """A channel thread or a direct conversation; the first post is the root, the rest replies."""

    key: Key
    channel: Key | None = None
    dm: list[Login] | None = None
    posts: list[Post] = Field(min_length=1)

    @model_validator(mode="after")
    def _one_place(self) -> Self:
        if (self.channel is None) == (self.dm is None):
            raise ValueError("a thread has either `channel` or `dm`")
        if self.dm is not None and not 2 <= len(set(self.dm)) <= 8:
            raise ValueError("a direct conversation has two to eight people, as chat allows")
        return self


class ChatFile(Strict):
    version: Literal[1]
    storyline: Key | None = None
    threads: list[Thread]


# content/git/*.yaml


class FileChange(Strict):
    path: str
    text: str | None = None  # None deletes the file


class Commit(Strict):
    by: Login
    at: Offset
    message: str
    files: list[FileChange] = Field(min_length=1)


class RepoHistory(Strict):
    """Commits on a repo's main branch, oldest first."""

    repo: Key
    commits: list[Commit] = Field(min_length=1)


class Review(Strict):
    by: Login
    at: Offset
    state: Literal["approved", "changes_requested", "comment"]
    body: str = ""


class PRComment(Strict):
    by: Login
    at: Offset
    text: str
    path: str | None = None  # a code comment on this line of the PR's change
    line: Annotated[int, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def _line(self) -> Self:
        if (self.path is None) != (self.line is None):
            raise ValueError("a code comment has both `path` and `line`")
        return self


class PullRequest(Strict):
    key: Key
    repo: Key
    by: Login
    at: Offset
    title: str
    body: str
    branch: Annotated[str, Field(pattern=r"^[a-z0-9]+([-/][a-z0-9]+)*$")]  # merged into main
    commits: list[Commit] = Field(min_length=1)
    reviewers: list[Login] = []
    reviews: list[Review] = []
    comments: list[PRComment] = []
    state: Literal["open", "merged", "closed"] = "open"
    closed_at: Offset | None = None
    merged_by: Login | None = None

    @model_validator(mode="after")
    def _closed(self) -> Self:
        if (self.state == "open") != (self.closed_at is None):
            raise ValueError("`closed_at` is set exactly when the PR is merged or closed")
        if (self.state == "merged") != (self.merged_by is not None):
            raise ValueError("`merged_by` is set exactly when the PR is merged")
        return self


class GitFile(Strict):
    version: Literal[1]
    storyline: Key | None = None
    repos: list[RepoHistory] = []
    pull_requests: list[PullRequest] = []


# content/tickets/*.yaml

Status = Literal["new", "in_progress", "waiting", "resolved", "closed", "rejected"]


class JournalEntry(Strict):
    """A comment, a change, or both."""

    by: Login
    at: Offset
    text: str = ""
    status: Status | None = None
    assignee: Login | None = None


class Link(Strict):
    kind: Literal["relates", "duplicates", "blocks", "precedes"]
    to: Key


class Ticket(Strict):
    key: Key
    project: Key
    tracker: Literal["bug", "feature", "task", "support", "request"]
    subject: str
    by: Login
    at: Offset
    description: str
    status: Status = "new"
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    assignee: Login | None = None
    # The project's audience, or Redmine's private flag: the owner team, the author and the
    # assignees (R6c). Tickets can't name other audiences: the tool has no way to show them.
    audience: Literal["project", "private"] = "project"
    journal: list[JournalEntry] = []
    links: list[Link] = []


class TicketFile(Strict):
    version: Literal[1]
    storyline: Key | None = None
    tickets: list[Ticket]


# content/docs/*.yaml


class Revision(Strict):
    by: Login
    at: Offset
    text: str
    summary: str = ""


class Page(Strict):
    key: Key
    book: Key
    chapter: str | None = None
    title: str
    audience: Visibility = "public"
    revisions: list[Revision] = Field(min_length=1)


class DocsFile(Strict):
    version: Literal[1]
    storyline: Key | None = None
    pages: list[Page]


CONTENT_KINDS: dict[str, type[Strict]] = {
    "chat": ChatFile,
    "git": GitFile,
    "tickets": TicketFile,
    "docs": DocsFile,
}
