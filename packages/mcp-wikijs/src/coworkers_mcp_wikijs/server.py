"""``build_server``: the FastMCP server with the Wiki.js tools and their risk classes.

Wiki.js's API keys act as its first admin and it can't act as another user, so the server
checks the requester's own rights before it reads or writes anything (M11), with Wiki.js's own
rule (``access.may``): their groups' permissions and page rules. Writes then go as the agent's
bot, signed in with the password the platform keeps for it, so Wiki.js applies the bot's rights
too and records the bot as their author (R15c); the text names the requester and the agent. A
bot without a password here can't write.

The tools are named and shaped as BookStack's, the first docs connector's, so the built-in
agents' prompts work unchanged (D31). Wiki.js has no books: a page lives at a path, so
``create_page`` takes one instead of a book.
"""

from __future__ import annotations

import asyncio
import base64
import html
import json
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Self

import httpx
from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from coworkers_mcp_wikijs.access import Group, Page, Rule, may

RISKS = {
    "search": "read",
    "get_page": "read",
    "comment_on_page": "write",
    "create_page": "hard_write",
    "update_page": "hard_write",
}
Audience = Literal["public", "restricted"]
MAX_PAGE_CHARS = 20_000
PATH = re.compile(r"^[a-z0-9][a-z0-9_-]*(/[a-z0-9][a-z0-9_-]*)*$")

PAGE_FIELDS = (
    "id path locale title description isPublished publishStartDate publishEndDate "
    "createdAt updatedAt tags{tag} scriptCss scriptJs"
)
# What Wiki.js's update clears unless it's sent again, with its GraphQL type.
KEPT_ON_UPDATE = {
    "description": "String",
    "publishStartDate": "Date",
    "publishEndDate": "Date",
    "scriptCss": "String",
    "scriptJs": "String",
}
GROUP_FIELDS = "id name permissions pageRules{deny match roles path locales}"
LOGIN = (
    "mutation($u:String!,$p:String!){authentication{login(username:$u,password:$p,"
    'strategy:"local"){responseResult{succeeded message} jwt}}}'
)


class _Hidden(ToolError):
    """The requester may not see it: search leaves such a hit out; any other error fails."""


def _group(g: dict[str, Any]) -> Group:
    rules = tuple(
        Rule(
            deny=bool(r.get("deny")),
            match=str(r.get("match")),
            roles=tuple(r.get("roles") or ()),
            path=str(r.get("path") or ""),
            locales=tuple(r.get("locales") or ()),
        )
        for r in g.get("pageRules") or []
    )
    return Group(frozenset(g.get("permissions") or ()), rules)


def _page_ref(page: dict[str, Any]) -> Page:
    tags = tuple(str(t.get("tag")) for t in page.get("tags") or [])
    return Page(path=page["path"], locale=page.get("locale") or "en", tags=tags)


def _published(page: dict[str, Any]) -> bool:
    """Wiki.js's view route: published, and inside its publishing window if it has one."""
    if not page.get("isPublished"):
        return False
    now = datetime.now(UTC)
    start, end = page.get("publishStartDate"), page.get("publishEndDate")
    if start and datetime.fromisoformat(start) > now:
        return False
    return not (end and datetime.fromisoformat(end) < now)


class _WikiJs:
    """One call's view of Wiki.js, through the API key, with the requester's rights."""

    def __init__(
        self,
        base_url: str,
        token: str,
        email: str | None,
        requester: str | None,
        public_group: str | None,
        transport: httpx.AsyncBaseTransport | None,
        writer: tuple[str, Callable[[], Awaitable[str]] | None] | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._transport = transport
        self._client = self._with(token)
        # The bot's name and how to get its session, or None when it has no password here.
        self._bot, self._session = writer or ("the agent's bot", None)
        self.login = requester  # the person's own name, for credits; their account is the email
        self._email = email
        self._public_group = public_group
        self.groups: list[Group] | None = None  # the requester's, once looked up
        self._public: list[Group] | None = None

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._client.aclose()

    def _with(self, token: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            headers={"Authorization": f"Bearer {token}"},
            transport=self._transport,
            timeout=20.0,
        )

    async def gql(self, query: str, *, what: str, **variables: Any) -> dict[str, Any]:
        return await self._send(self._client, None, query, what, variables)

    async def write(self, query: str, *, what: str, **variables: Any) -> dict[str, Any]:
        """A write as the bot: Wiki.js checks the bot's own rights and records it as author."""
        if self._session is None:
            raise ToolError(
                f"{self._bot} has no Wiki.js account to write with; an admin adds it to "
                "the connector's BOT_GROUPS"
            )
        async with self._with(await self._session()) as client:
            return await self._send(client, f"the bot {self._bot}", query, what, variables)

    @staticmethod
    async def _send(
        client: httpx.AsyncClient,
        bot: str | None,
        query: str,
        what: str,
        variables: dict[str, Any],
    ) -> dict[str, Any]:
        """One GraphQL call; ``bot`` names the bot it's made as, for its refusals."""
        refused = f"{bot} can't see or change it" if bot else "the requester can't see it"
        try:
            resp = await client.post("/graphql", json={"query": query, "variables": variables})
        except httpx.HTTPError:
            raise ToolError("Wiki.js didn't answer; try again later") from None
        if resp.status_code in (401, 403):
            raise ToolError("Wiki.js refused the platform's credential")
        if resp.status_code != 200:
            raise ToolError(f"Wiki.js answered with HTTP {resp.status_code}")
        body = resp.json()
        errors = body.get("errors") or []
        if errors:
            message = str(errors[0].get("message") or "")
            # Wiki.js's limits answer "You are trying to access '<field>' too often".
            if any(word in message.lower() for word in ("too often", "rate limit", "too many")):
                raise ToolError("Wiki.js limits how often this can be done; try again shortly")
            # Forbidden, missing and anything else: one answer, which reveals nothing.
            raise ToolError(f"{what} wasn't found, or {refused}")
        data = body.get("data") or {}
        result = _result(data)
        if result is not None and not result.get("succeeded"):
            message = str(result.get("message") or "")[:300]
            raise ToolError(f"Wiki.js refused {bot or 'it'}: {message}")
        return data

    async def requester(self) -> list[Group] | None:
        """The requester's groups; None in own-account mode, where the key reads as itself."""
        if self._email is None:
            return None
        if self.groups is None:
            found = await self.gql(
                "query($q:String!){users{search(query:$q){id email}}}",
                what="the requester",
                q=self._email.lower(),  # Wiki.js keeps emails in lower case; its search is exact
            )
            want = self._email.lower()
            users = [
                u
                for u in (found.get("users") or {}).get("search") or []
                if str(u.get("email", "")).lower() == want
            ]
            if len(users) != 1:
                raise ToolError("the requester has no Wiki.js account")
            full = await self.gql(
                f"query($id:Int!){{users{{single(id:$id){{isActive groups{{{GROUP_FIELDS}}}}}}}}}",
                what="the requester",
                id=int(users[0]["id"]),
            )
            user = (full.get("users") or {}).get("single") or {}
            if not user.get("isActive"):
                raise ToolError("the requester has no Wiki.js account")
            self.groups = [_group(g) for g in user.get("groups") or []]
        return self.groups

    async def may(self, permissions: list[str], page: dict[str, Any] | None) -> bool:
        groups = await self.requester()
        if groups is None:
            return True
        return may(groups, permissions, _page_ref(page) if page is not None else None)

    async def page(self, page_id: int) -> dict[str, Any]:
        data = await self.gql(
            f"query($id:Int!){{pages{{single(id:$id){{{PAGE_FIELDS} content render}}}}}}",
            what=f"page {page_id}",
            id=page_id,
        )
        page = (data.get("pages") or {}).get("single")
        if not page:
            raise _Hidden(f"page {page_id} wasn't found, or the requester can't see it")
        return page

    async def page_at(self, path: str, locale: str) -> dict[str, Any]:
        """The page at a path: a search hit's ``id`` is the search index's own, not the page's."""
        data = await self.gql(
            "query($p:String!,$l:String!){pages{singleByPath(path:$p,locale:$l)"
            f"{{{PAGE_FIELDS} content render}}}}}}",
            what=f"page {path}",
            p=path,
            l=locale,
        )
        page = (data.get("pages") or {}).get("singleByPath")
        if not page:
            raise _Hidden(f"page {path} wasn't found, or the requester can't see it")
        return page

    async def audience(self, page: dict[str, Any]) -> Audience:
        """``public`` when the group every employee is in may read it; else restricted."""
        if self._public is None:
            self._public = []
            if self._public_group:
                listed = await self.gql("{groups{list{id name}}}", what="the groups")
                ids = [
                    g["id"]
                    for g in (listed.get("groups") or {}).get("list") or []
                    if g.get("name") == self._public_group
                ]
                for group_id in ids[:1]:
                    one = await self.gql(
                        f"query($id:Int!){{groups{{single(id:$id){{{GROUP_FIELDS}}}}}}}",
                        what="the groups",
                        id=group_id,
                    )
                    self._public.append(_group((one.get("groups") or {}).get("single") or {}))
        if not self._public or not _published(page):
            return "restricted"
        return "public" if may(self._public, ["read:pages"], _page_ref(page)) else "restricted"


def _result(node: Any) -> dict[str, Any] | None:
    """The first ``responseResult`` in a mutation's answer."""
    if isinstance(node, dict):
        if isinstance(node.get("responseResult"), dict):
            return node["responseResult"]
        for value in node.values():
            found = _result(value)
            if found is not None:
                return found
    return None


def build_server(
    base_url: str,
    token: str,
    *,
    public_url: str | None = None,
    public_group: str | None = None,
    read_only: bool = False,
    own_account: bool = False,
    bot_credentials: Mapping[str, tuple[str, str]] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastMCP:
    """The Wiki.js MCP server.

    - ``token`` is a full-access API key, which must see everything so it can check the
      requester's rights.
    - The requester is the Wiki.js user whose email is ``_meta.act_as`` (Wiki.js signs people
      in by email); the platform finds that email for them (D38). ``_meta.requester``, the
      person's own login, names them in credits.
    - ``public_group``: the group every employee is in; content it may read is ``public``
      (S22). Without one, everything is restricted.
    - ``bot_credentials``: bot → its account's email and password (R15c). A write goes as
      ``_meta.bot``, signed in with those; its session is kept until shortly before it ends.
      A bot without one can't write.
    - ``read_only``, ``own_account`` and ``transport`` as in the Redmine server.
    """
    links = (public_url or base_url).rstrip("/")
    server = FastMCP("wikijs", mask_error_details=True)
    sessions: dict[str, tuple[str, float]] = {}  # bot → its session token and when it ends
    signing_in: dict[str, asyncio.Lock] = {}  # one sign-in at a time per bot

    async def session(bot: str, email: str, password: str) -> str:
        """The bot's session, signing in again only near its end: Wiki.js allows a few
        sign-ins a minute per address."""
        async with signing_in.setdefault(bot, asyncio.Lock()):
            have = sessions.get(bot)
            if have and have[1] - time.time() > 120:
                return have[0]
            jwt = await sign_in(bot, email, password)
            sessions[bot] = (jwt, _expires(jwt))
            return jwt

    async def sign_in(bot: str, email: str, password: str) -> str:
        async with httpx.AsyncClient(
            base_url=base_url.rstrip("/"), transport=transport, timeout=20.0
        ) as client:
            try:
                resp = await client.post(
                    "/graphql", json={"query": LOGIN, "variables": {"u": email, "p": password}}
                )
            except httpx.HTTPError:
                raise ToolError("Wiki.js didn't answer; try again later") from None
        try:
            body = resp.json()
        except ValueError:
            body = {}
        login = ((body.get("data") or {}).get("authentication") or {}).get("login") or {}
        jwt = login.get("jwt")
        if not jwt:
            message = str((body.get("errors") or [{}])[0].get("message") or "").lower()
            if any(words in message for words in ("too often", "too many")):
                raise ToolError("Wiki.js limits how often this can be done; try again shortly")
            raise ToolError(
                f"Wiki.js refused the sign-in of the bot {bot}. If its password was changed in "
                "Wiki.js, an admin deletes its account there and restarts the platform, which "
                "makes it again"
            )
        return str(jwt)

    def meta_of(ctx: Context) -> dict[str, Any]:
        return dict(ctx.request_context.meta or {}) if ctx.request_context else {}

    def wikijs(ctx: Context) -> _WikiJs:
        meta = meta_of(ctx)
        act_as = meta.get("act_as")
        if not (isinstance(act_as, str) and act_as.strip()):
            act_as = None
        if act_as is None and not own_account:
            raise ToolError("this server only acts for a named requester")
        requester = meta.get("requester")
        if not (isinstance(requester, str) and requester.strip()):
            requester = None if meta.get("as_bot") else act_as  # a bot's own run has no one
        bot = meta.get("bot")
        writer = None
        if isinstance(bot, str) and bot:
            found = (bot_credentials or {}).get(bot)
            writer = (bot, (lambda: session(bot, *found)) if found else None)
        return _WikiJs(base_url, token, act_as, requester, public_group, transport, writer)

    def credit(ctx: Context, login: str | None) -> str:
        agent = meta_of(ctx).get("agent") or "an agent"
        return f"for @{login} via the agent {agent}" if login else f"via {agent}"

    def tool(name: str, *, title: str) -> Any:
        risk = RISKS[name]
        return server.tool(
            name=name,
            meta={"risk": risk},
            annotations={"title": title, "readOnlyHint": risk == "read"},
        )

    async def visible_page(w: _WikiJs, page_id: int) -> dict[str, Any]:
        return await visible(w, await w.page(page_id))

    async def visible(w: _WikiJs, page: dict[str, Any]) -> dict[str, Any]:
        """The page, if the requester may read it, as Wiki.js's page view decides: read access,
        and published unless they may edit it."""
        page_id = page["id"]
        readable = await w.may(["read:pages"], page)
        if not readable or (not _published(page) and not await w.may(["write:pages"], page)):
            raise _Hidden(f"page {page_id} wasn't found, or the requester can't see it")
        return page

    async def summary(
        w: _WikiJs, page: dict[str, Any], audience: Audience | None = None
    ) -> dict[str, Any]:
        return {
            "audience": audience or await w.audience(page),
            "id": int(page["id"]),
            "name": page.get("title"),
            "url": f"{links}/{page['path']}",
            "path": page["path"],
            "updated_at": page.get("updatedAt"),
        }

    @tool("search", title="Search the wiki")
    async def search(
        query: Annotated[str, Field(min_length=1, description="Words to look for")],
        ctx: Context,
        limit: Annotated[int, Field(ge=1, le=20)] = 8,
    ) -> list[dict[str, Any]]:
        """Wiki pages the requester may read that match, best first, with a short preview."""
        async with wikijs(ctx) as w:
            await w.requester()  # an unknown requester fails here, not as hidden results

            async def hits(words: str) -> list[dict[str, Any]]:
                found = await w.gql(
                    "query($q:String!){pages{search(query:$q){results{id path locale}}}}",
                    what="the search",
                    q=words,
                )
                return ((found.get("pages") or {}).get("search") or {}).get("results") or []

            # Wiki.js matches pages with every word; when that finds nothing, try the longest
            # words one by one, so a long question still finds its page.
            results = await hits(query)
            if not results and len(words := query.split()) > 1:
                seen: set[str] = set()
                for word in sorted(words, key=len, reverse=True)[:3]:
                    for hit in await hits(word):
                        if hit["path"] not in seen:
                            seen.add(hit["path"])
                            results.append(hit)
            out: list[dict[str, Any]] = []
            for hit in results:
                if len(out) >= limit:
                    break
                try:
                    page = await visible(w, await w.page_at(hit["path"], hit.get("locale") or "en"))
                except _Hidden:
                    continue  # not the requester's to see: left out, not named
                preview = page.get("description") or _text(page.get("render") or "")
                out.append(await summary(w, page) | {"preview": preview[:300]})
            return out

    @tool("get_page", title="Read a wiki page")
    async def get_page(page_id: int, ctx: Context) -> dict[str, Any]:
        """One wiki page's text, with when it was last updated and its tags."""
        async with wikijs(ctx) as w:
            page = await visible_page(w, page_id)
            # The markdown source needs its own right in Wiki.js; else the rendered text.
            source = await w.may(["read:source"], page)
            text = (page.get("content") if source else _text(page.get("render") or "")) or ""
            base = await summary(w, page)
        return base | {
            "text": text[:MAX_PAGE_CHARS],
            "truncated": len(text) > MAX_PAGE_CHARS,
            "created_at": page.get("createdAt"),
            "tags": [t.get("tag") for t in page.get("tags") or []],
        }

    if read_only:
        return server

    @tool("comment_on_page", title="Comment on a wiki page")
    async def comment_on_page(
        page_id: int, text: Annotated[str, Field(min_length=1)], ctx: Context
    ) -> dict[str, Any]:
        """Add a comment to a wiki page, for example to flag that it's out of date."""
        async with wikijs(ctx) as w:
            page = await visible_page(w, page_id)
            if not await w.may(["write:comments"], page):
                raise ToolError("the requester may not comment on this page")
            audience = await w.audience(page)  # the comment is seen by the page's readers
            await w.write(
                "mutation($id:Int!,$c:String!){comments{create(pageId:$id,content:$c)"
                "{responseResult{succeeded message} id}}}",
                what=f"page {page_id}",
                id=page_id,
                c=signed(text, credit(ctx, w.login)),
            )
        return {
            "audience": audience,
            "id": page_id,
            "url": f"{links}/{page['path']}",
            "commented": True,
        }

    @tool("create_page", title="Create a wiki page")
    async def create_page(
        name: Annotated[str, Field(min_length=1, max_length=255)],
        markdown: Annotated[str, Field(min_length=1)],
        path: Annotated[
            str,
            Field(description="Where the page lives, lower case: 'engineering/new-runbook'"),
        ],
        ctx: Context,
    ) -> dict[str, Any]:
        """Create a page at a path the requester may write to."""
        path = path.strip().strip("/")
        if not PATH.match(path):
            raise ToolError("a path is lower-case words joined by - or _, separated by /")
        async with wikijs(ctx) as w:
            where = {"path": path, "locale": "en", "tags": []}
            if not await w.may(["write:pages"], where):
                raise ToolError("the requester may not add pages there")
            # Worked out before the write, so a failed read can't fail a write that landed.
            audience = await w.audience(where | {"isPublished": True})
            made = await w.write(
                "mutation($c:String!,$p:String!,$t:String!){pages{create(content:$c,"
                'description:"",editor:"markdown",isPublished:true,isPrivate:false,'
                'locale:"en",path:$p,tags:[],title:$t){responseResult{succeeded message} '
                "page{id path title updatedAt}}}}",
                what="the new page",
                c=markdown.rstrip() + "\n\n" + _note(f"Created {credit(ctx, w.login)}"),
                p=path,
                t=name,
            )
            return await summary(w, made["pages"]["create"]["page"], audience)

    @tool("update_page", title="Edit a wiki page")
    async def update_page(
        page_id: int,
        markdown: Annotated[str, Field(min_length=1, description="The page's whole new text")],
        summary_of_change: Annotated[str, Field(min_length=1, max_length=120)],
        ctx: Context,
        name: Annotated[str | None, Field(max_length=255)] = None,
    ) -> dict[str, Any]:
        """Replace a page's text, as a new version the page's history keeps."""
        async with wikijs(ctx) as w:
            page = await visible_page(w, page_id)
            # Wiki.js's own update checks the path and locale, not the page's tags.
            if not await w.may(["write:pages"], page | {"tags": []}):
                raise ToolError(f"the requester may not edit page {page_id}")
            audience = await w.audience(page)
            # Wiki.js keeps no change summary, so it goes in the text, out of sight. An update
            # that doesn't name isPublished unpublishes the page: it keeps its own.
            # Its tags, publishing window, description and CSS and JS go back as they were too:
            # Wiki.js clears what an update doesn't send (and fails without tags).
            note = _note(f"{summary_of_change} ({credit(ctx, w.login)})")
            kept = {k: page[k] for k in KEPT_ON_UPDATE if page.get(k)}
            params = "".join(f",${k}:{KEPT_ON_UPDATE[k]}" for k in kept)
            args = "".join(f",{k}:${k}" for k in kept)
            await w.write(
                f"mutation($id:Int!,$c:String!,$t:String!,$pub:Boolean!,$g:[String]!{params})"
                f"{{pages{{update(id:$id,content:$c,title:$t,tags:$g,isPublished:$pub{args})"
                "{responseResult{succeeded message}}}}",
                what=f"page {page_id}",
                id=page_id,
                c=markdown.rstrip() + "\n\n" + note,
                t=name or page.get("title") or "",
                pub=bool(page.get("isPublished")),
                g=[t.get("tag") for t in page.get("tags") or []],
                **kept,
            )
            return await summary(w, page | {"title": name or page.get("title")}, audience)

    return server


def _expires(jwt: str) -> float:
    """When a Wiki.js session token ends (its ``exp``), read without checking its signature:
    only to know when to sign in again. Unreadable, it's kept a while: Wiki.js's sessions last
    half an hour, and signing in for every write would run into its limit."""
    try:
        part = jwt.split(".")[1]
        return float(json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))["exp"])
    except IndexError, ValueError, KeyError, TypeError:
        return time.time() + 600


def _note(text: str) -> str:
    """A line hidden in a page's text: an HTML comment, its text escaped so it can't end it."""
    return f"<!-- {html.escape(text, quote=False)} -->\n"


def signed(text: str, credit: str) -> str:
    """A comment as the server writes it: the text, then who it's for and the agent."""
    return f"{text.rstrip()}\n\n*({credit})*"


def _text(fragment: str) -> str:
    """Plain text of rendered HTML: tags dropped, entities decoded, blank runs folded."""
    out, depth = [], 0
    for ch in fragment:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth = max(0, depth - 1)
            out.append(" ")
        elif depth == 0:
            out.append(ch)
    return re.sub(r"\s+", " ", html.unescape("".join(out))).strip()
