"""The bootstrap's MS4 part (D19, M41): the scenario seed.

Reads ``scenario-seed/*.yaml`` and writes each object into its system through the API, as its
author, using the shared agent accounts the earlier parts set up (their credentials are in the
secrets store). Each object is recorded in the ``scenario_objects`` ledger. On a ledger miss
it's first looked up by its natural key and adopted if found, so a rerun, a lost ledger or a
run from another database creates nothing twice. Nothing here reaches a platform agent's
prompt: the ledger is the marker, and the objects carry none (D19).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
import psycopg
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from coworkers_platform import connectors
from coworkers_platform.connectors import MattermostSettings
from coworkers_platform.secrets import SecretsStore
from coworkers_platform.settings import Settings

log = logging.getLogger(__name__)

_REF = re.compile(r"\{(UC\d+-\d+)\.([a-z_]+)\}")
Login = Annotated[str, Field(pattern=r"^[a-z0-9._-]+$")]


class ScenarioError(Exception):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RedmineIssue(_Strict):
    project: str
    author: Login
    subject: str
    description: str
    private: bool = False


class BookStackPage(_Strict):
    book: str
    author: Login
    name: str
    markdown: str


class GiteaReview(_Strict):
    repo: str
    number: int
    by: Login
    body: str


class Post(_Strict):
    by: Login
    text: str


class MattermostThread(_Strict):
    channel: str
    posts: list[Post] = Field(min_length=1)
    bots: list[str] = Field(default_factory=list)


class SeedObject(_Strict):
    key: str = Field(pattern=r"^[a-z_]+$")
    redmine_issue: RedmineIssue | None = None
    bookstack_page: BookStackPage | None = None
    gitea_review: GiteaReview | None = None
    mattermost_thread: MattermostThread | None = None

    @model_validator(mode="after")
    def _one_kind(self) -> SeedObject:
        if len([k for k in self.kinds() if k[1] is not None]) != 1:
            raise ValueError(f"object {self.key!r} needs exactly one kind")
        return self

    def kinds(self) -> list[tuple[str, Any]]:
        return [
            ("redmine", self.redmine_issue),
            ("bookstack", self.bookstack_page),
            ("gitea", self.gitea_review),
            ("mattermost", self.mattermost_thread),
        ]

    @property
    def system(self) -> str:
        return next(name for name, value in self.kinds() if value is not None)


class Scenario(_Strict):
    id: str = Field(pattern=r"^UC\d+-\d+$")
    about: str
    objects: list[SeedObject]


class ScenarioFile(_Strict):
    version: Literal[1]
    scenarios: list[Scenario]


def load_scenarios(scenario_dir: Path) -> list[Scenario]:
    """Every scenario, by file then order. Fails on a bad file, a repeated ID, or a reference
    to an object that doesn't come before it."""
    out: list[Scenario] = []
    seen: set[tuple[str, str]] = set()
    for path in sorted(scenario_dir.glob("UC*.yaml")):
        try:
            parsed = ScenarioFile.model_validate(yaml.safe_load(path.read_bytes()))
        except (yaml.YAMLError, ValidationError) as e:
            raise ScenarioError(f"{path.name}: {e}") from e
        for scenario in parsed.scenarios:
            if any(s.id == scenario.id for s in out):
                raise ScenarioError(f"{path.name}: scenario {scenario.id} appears twice")
            for obj in scenario.objects:
                for ref in _REF.findall(yaml.safe_dump(obj.model_dump())):
                    if ref not in seen:
                        raise ScenarioError(
                            f"{path.name}: {scenario.id}.{obj.key} refers to {ref[0]}.{ref[1]} "
                            "before it exists"
                        )
                seen.add((scenario.id, obj.key))
            out.append(scenario)
    return out


def render(text: str, refs: Mapping[tuple[str, str], str]) -> str:
    """``text`` with each ``{UC7-01.legal}`` replaced by that object's ref."""

    def sub(match: re.Match[str]) -> str:
        key = (match.group(1), match.group(2))
        if key not in refs:
            raise ScenarioError(f"no object {key[0]}.{key[1]} in the ledger")
        return refs[key]

    return _REF.sub(sub, text)


async def ledger(conn: psycopg.AsyncConnection) -> dict[tuple[str, str], str]:
    """Every recorded object: ``(scenario, key) → ref``. Eval tooling reads it this way."""
    cur = await conn.execute("SELECT scenario, key, ref FROM scenario_objects")
    return {(s, k): r for s, k, r in await cur.fetchall()}


async def thread_post(conn: psycopg.AsyncConnection, scenario: str) -> str | None:
    """The ID of a scenario's Mattermost thread (its first post), or ``None`` if it has none.
    The object keyed ``thread`` first, as the evals pick it, else its only Mattermost post."""
    cur = await conn.execute(
        "SELECT ref FROM scenario_objects WHERE scenario = %s AND system = 'mattermost'"
        " ORDER BY key <> 'thread', key LIMIT 1",
        (scenario,),
    )
    row = await cur.fetchone()
    return row[0] if row else None


async def _record(
    conn: psycopg.AsyncConnection, scenario: str, key: str, system: str, ref: str
) -> None:
    await conn.execute(
        "INSERT INTO scenario_objects (scenario, key, system, ref) VALUES (%s, %s, %s, %s)"
        " ON CONFLICT (scenario, key) DO UPDATE SET system = EXCLUDED.system, ref = EXCLUDED.ref",
        (scenario, key, system, ref),
    )


def _ok(resp: httpx.Response, what: str) -> Any:
    if resp.status_code >= 300:
        raise ScenarioError(f"{what}: HTTP {resp.status_code} {resp.text[:300]}")
    return resp.json() if resp.content else None


@dataclass
class _Systems:
    """The shared agent accounts' clients: each writes as the object's author."""

    redmine: httpx.AsyncClient | None
    gitea: httpx.AsyncClient | None
    bookstack: httpx.AsyncClient | None
    mattermost: httpx.AsyncClient | None
    mattermost_team: str

    async def aclose(self) -> None:
        for client in (self.redmine, self.gitea, self.bookstack, self.mattermost):
            if client is not None:
                await client.aclose()

    def need(self, system: str) -> httpx.AsyncClient:
        client = getattr(self, system)
        if client is None:
            raise ScenarioError(f"{system} isn't set up (no URL or no credential on file)")
        return client

    # Redmine: as the author, through Switch-User.

    async def find_issue(self, item: RedmineIssue) -> str | None:
        client = self.need("redmine")
        resp = await client.get(
            "/issues.json",
            params={
                "project_id": item.project,
                "status_id": "*",
                "subject": f"~{item.subject}",
                "limit": 100,
            },
        )
        for issue in _ok(resp, f"find ticket {item.subject!r}")["issues"]:
            if issue["subject"] == item.subject:
                return str(issue["id"])
        return None

    async def create_issue(self, item: RedmineIssue, refs: Mapping[tuple[str, str], str]) -> str:
        body = {
            "project_id": item.project,
            "subject": item.subject,
            "description": render(item.description, refs),
            "is_private": item.private,
        }
        resp = await self.need("redmine").post(
            "/issues.json",
            json={"issue": body},
            headers={"X-Redmine-Switch-User": item.author},
        )
        return str(_ok(resp, f"file ticket {item.subject!r} as {item.author}")["issue"]["id"])

    # BookStack: as the shared account, then owned by the author.

    async def find_page(self, item: BookStackPage) -> str | None:
        client = self.need("bookstack")
        book = await self._book(item.book)
        resp = await client.get(
            "/api/pages", params={"filter[book_id]": book, "filter[name]": item.name}
        )
        pages = [p for p in _ok(resp, f"find page {item.name!r}")["data"] if p["name"] == item.name]
        return str(pages[0]["id"]) if pages else None

    async def _book(self, slug: str) -> int:
        resp = await self.need("bookstack").get("/api/books", params={"filter[slug]": slug})
        books = _ok(resp, f"find book {slug}")["data"]
        if not books:
            raise ScenarioError(f"BookStack has no book {slug}")
        return books[0]["id"]

    async def create_page(self, item: BookStackPage, refs: Mapping[tuple[str, str], str]) -> str:
        client = self.need("bookstack")
        page = _ok(
            await client.post(
                "/api/pages",
                json={
                    "book_id": await self._book(item.book),
                    "name": item.name,
                    "markdown": render(item.markdown, refs),
                },
            ),
            f"create page {item.name!r}",
        )
        email = f"{item.author}@foo.example"
        users = _ok(await client.get("/api/users", params={"filter[email]": email}), "find a user")
        if users["data"]:
            _ok(
                await client.put(
                    f"/api/content-permissions/page/{page['id']}",
                    json={"owner_id": users["data"][0]["id"]},
                ),
                f"give page {item.name!r} to {item.author}",
            )
        return str(page["id"])

    # Gitea: as the reviewer, through Sudo.

    async def find_review(self, item: GiteaReview) -> str | None:
        resp = await self.need("gitea").get(
            f"/api/v1/repos/{item.repo}/pulls/{item.number}/reviews"
        )
        for review in _ok(resp, f"read reviews of {item.repo}#{item.number}") or []:
            if (review.get("user") or {}).get("login") == item.by and (
                review.get("body") or ""
            ).strip() == item.body.strip():
                return str(review["id"])
        return None

    async def create_review(self, item: GiteaReview, refs: Mapping[tuple[str, str], str]) -> str:
        resp = await self.need("gitea").post(
            f"/api/v1/repos/{item.repo}/pulls/{item.number}/reviews",
            json={"event": "COMMENT", "body": render(item.body, refs)},
            headers={"Sudo": item.by},
        )
        return str(_ok(resp, f"review {item.repo}#{item.number} as {item.by}")["id"])

    # Mattermost: as each author, with a short-lived token the reader bot makes and revokes.

    async def _channel(self, name: str) -> dict[str, Any]:
        client = self.need("mattermost")
        team = _ok(await client.get(f"/api/v4/teams/name/{self.mattermost_team}"), "find the team")
        return _ok(
            await client.get(f"/api/v4/teams/{team['id']}/channels/name/{name}"),
            f"find channel {name}",
        )

    async def _user_id(self, login: str) -> str:
        found = await self.need("mattermost").get(f"/api/v4/users/username/{login}")
        return _ok(found, f"find {login} in Mattermost")["id"]

    async def find_thread(
        self, item: MattermostThread, refs: Mapping[tuple[str, str], str]
    ) -> str | None:
        client = self.need("mattermost")
        channel = await self._channel(item.channel)
        first = item.posts[0]
        author, text = await self._user_id(first.by), render(first.text, refs)
        for page in range(10):
            resp = await client.get(
                f"/api/v4/channels/{channel['id']}/posts", params={"page": page, "per_page": 200}
            )
            found = _ok(resp, f"read {item.channel}")
            for post in found["posts"].values():
                if (
                    not post.get("root_id")
                    and post["user_id"] == author
                    and post["message"] == text
                ):
                    return post["id"]
            if len(found["order"]) < 200:
                return None
        return None

    async def create_thread(
        self, item: MattermostThread, refs: Mapping[tuple[str, str], str]
    ) -> str:
        client = self.need("mattermost")
        channel = await self._channel(item.channel)
        root_id: str | None = None
        for post in item.posts:
            uid = await self._user_id(post.by)
            # An author outside a public channel joins it, as they would to post there; never
            # a private one, which would give them its history.
            member = await client.get(f"/api/v4/channels/{channel['id']}/members/{uid}")
            if member.status_code == 404 and channel.get("type") != "O":
                raise ScenarioError(f"{post.by} isn't in the private channel {item.channel}")
            if member.status_code == 404:
                _ok(
                    await client.post(
                        f"/api/v4/channels/{channel['id']}/members", json={"user_id": uid}
                    ),
                    f"add {post.by} to {item.channel}",
                )
            made = _ok(
                await client.post(
                    f"/api/v4/users/{uid}/tokens",
                    json={"description": "scenario seed, revoked at once"},
                ),
                f"make a token for {post.by}",
            )
            try:
                resp = await client.post(
                    "/api/v4/posts",
                    json={
                        "channel_id": channel["id"],
                        "message": render(post.text, refs),
                        "root_id": root_id or "",
                    },
                    headers={"Authorization": f"Bearer {made['token']}"},
                )
                created = _ok(resp, f"post in {item.channel} as {post.by}")
            finally:
                await client.post("/api/v4/users/tokens/revoke", json={"token_id": made["id"]})
            root_id = root_id or created["id"]
        # Agents serve the channels their scenarios use; added only when the thread is new, so
        # a bot removed later stays out (H3).
        for bot in item.bots:
            found = await client.get(f"/api/v4/users/username/{bot}")
            if found.status_code != 200:
                log.warning("no such bot for a scenario channel", extra={"bot": bot})
                continue
            _ok(
                await client.post(
                    f"/api/v4/channels/{channel['id']}/members",
                    json={"user_id": found.json()["id"]},
                ),
                f"add {bot} to {item.channel}",
            )
        assert root_id is not None
        return root_id


# How each connector's shared account authenticates; the scenario seed writes through all four.
_AUTH = {
    "redmine": ("X-Redmine-API-Key", "{}"),
    "gitea": ("Authorization", "token {}"),
    "bookstack": ("Authorization", "Token {}"),
    "mattermost": ("Authorization", "Bearer {}"),
}


async def _systems(conn: Any, store: SecretsStore, enabled: connectors.Enabled) -> _Systems:
    async def client(name: str) -> httpx.AsyncClient | None:
        value = await store.get(conn, connectors.BY_NAME[name].secret, kind="api_key")
        if value is None:
            return None
        header, fmt = _AUTH[name]
        return httpx.AsyncClient(
            base_url=enabled[name].base_url, headers={header: fmt.format(value)}, timeout=30
        )

    mattermost = enabled["mattermost"]
    assert isinstance(mattermost, MattermostSettings) and mattermost.team is not None
    return _Systems(
        redmine=await client("redmine"),
        gitea=await client("gitea"),
        bookstack=await client("bookstack"),
        mattermost=await client("mattermost"),
        mattermost_team=mattermost.team,
    )


async def ensure_scenarios(
    settings: Settings, enabled: connectors.Enabled, *, systems: _Systems | None = None
) -> dict[str, int]:
    """Write every scenario object that's missing; returns how many were created, adopted
    (found by natural key) and already recorded. One object's failure stops only its
    scenario; the error lists every scenario that didn't finish. It writes to all four
    connectors' tools, so it needs all four enabled."""
    if settings.scenario_dir is None or not settings.scenario_dir.is_dir():
        log.info("no scenario seed configured; skipping it")
        return {}
    if off := sorted(_AUTH.keys() - enabled.keys()):
        log.info("the scenario seed needs every connector; skipping it", extra={"off": off})
        return {}
    if settings.secrets_key is None:
        raise ScenarioError("the secrets key is needed to read the agent accounts' credentials")
    scenarios = load_scenarios(settings.scenario_dir)
    store = SecretsStore(settings.secrets_key.get_secret_value())
    counts = {"created": 0, "adopted": 0, "recorded": 0}
    failed: list[str] = []
    url = settings.database_url.get_secret_value()
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        own = systems is None
        systems = systems or await _systems(conn, store, enabled)
        try:
            refs = await ledger(conn)
            for scenario in scenarios:
                try:
                    for obj in scenario.objects:
                        state = await _ensure(conn, systems, scenario.id, obj, refs)
                        counts[state] += 1
                except ScenarioError, httpx.HTTPError:
                    log.exception("couldn't seed a scenario", extra={"scenario": scenario.id})
                    failed.append(scenario.id)
        finally:
            if own:
                await systems.aclose()
    log.info("scenario seed", extra={"objects": counts, "failed": failed})
    if failed:
        raise ScenarioError(f"these scenarios aren't seeded: {', '.join(failed)}")
    return counts


async def _ensure(
    conn: Any, systems: _Systems, scenario: str, obj: SeedObject, refs: dict[tuple[str, str], str]
) -> str:
    key = (scenario, obj.key)
    if key in refs:
        return "recorded"
    match obj.system:
        case "redmine":
            item = obj.redmine_issue
            assert item is not None
            ref, state = await systems.find_issue(item), "adopted"
            if ref is None:
                ref, state = await systems.create_issue(item, refs), "created"
        case "bookstack":
            page = obj.bookstack_page
            assert page is not None
            ref, state = await systems.find_page(page), "adopted"
            if ref is None:
                ref, state = await systems.create_page(page, refs), "created"
        case "gitea":
            review = obj.gitea_review
            assert review is not None
            ref, state = await systems.find_review(review), "adopted"
            if ref is None:
                ref, state = await systems.create_review(review, refs), "created"
        case _:
            thread = obj.mattermost_thread
            assert thread is not None
            ref, state = await systems.find_thread(thread, refs), "adopted"
            if ref is None:
                ref, state = await systems.create_thread(thread, refs), "created"
    await _record(conn, scenario, obj.key, obj.system, ref)
    refs[key] = ref
    log.info("scenario object " + state, extra={"scenario": scenario, "key": obj.key})
    return state
