"""What evals need from each connector beyond its MCP server: how to take back a write a case
made, as the shared account, so the next case and the next run see the same data (M27).

One table, ``UNDO``, keyed by connector name, then by tool. A connector whose tools write
during evals adds its entries here (docs/connectors/adding.md). A write with no entry is left in
place, with a warning, and ``scripts/seed verify`` shows it.
"""

from __future__ import annotations

import html
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx

from coworkers_platform.audit import AuditRow
from coworkers_platform.identity import Accounts

# How long before its call is logged a comment may have been made, and the clocks' skew.
WINDOW, SKEW = timedelta(minutes=10), timedelta(minutes=1)


@dataclass(frozen=True)
class Undo:
    """One write to take back: its audit entry, and the connector's admin client."""

    entry: AuditRow
    client: httpx.AsyncClient  # the shared account's, on the connector's base URL
    accounts: Accounts  # each requester's account per tool, as the run used (D38)

    @property
    def args(self) -> dict[str, Any]:
        return self.entry.body.get("args") or {}

    @property
    def result(self) -> Any:
        return self.entry.body.get("result")

    def near(self, stamp: str | None) -> bool:
        """Whether a time the tool reports falls in the minutes before the call was logged."""
        made = datetime.fromisoformat(stamp) if stamp else None
        logged = self.entry.created_at
        return made is not None and logged - WINDOW <= made <= logged + SKEW

    def signed(self) -> str:
        """A comment's body as the servers write it: the text, then the agent's footer."""
        return f"{self.args['text']}\n\n(via the agent {self.entry.agent})"

    def credit(self) -> str:
        """Who a docs comment names, as the docs servers write it: the requester and the
        agent, or the agent alone in a bot's own run (D40)."""
        if self.entry.requester:
            return f"for @{self.entry.requester} via the agent {self.entry.agent}"
        return f"via {self.entry.agent}"


# Takes the write back. False when there was nothing of the case's to take back (a comment
# not found), which the runner reports for a look by hand.
Undoer = Callable[[Undo], Awaitable[bool]]


class UndoError(Exception):
    """An undoer couldn't take its write back, for a reason other than the tool's API (such as
    an override's own tooling, R14): logged like an API failure, so the session goes on."""


async def _redmine_issue(u: Undo) -> bool:
    if not (isinstance(u.result, dict) and "id" in u.result):
        return False
    (await u.client.delete(f"/issues/{u.result['id']}.json")).raise_for_status()
    return True


async def _redmine_link(u: Undo) -> bool:
    if not (isinstance(u.result, dict) and "relation_id" in u.result):
        return False
    resp = await u.client.delete(f"/relations/{int(u.result['relation_id'])}.json")
    if resp.status_code == 404:  # already gone
        return False
    resp.raise_for_status()
    return True


async def _redmine_comment(u: Undo) -> bool:
    resp = await u.client.get(
        f"/issues/{int(u.args['issue_id'])}.json", params={"include": "journals"}
    )
    ids = [
        j["id"]
        for j in resp.raise_for_status().json()["issue"].get("journals") or []
        if j.get("notes") == u.signed() and u.near(j.get("created_on"))
    ]
    if ids:
        # Redmine deletes a journal entry whose notes are emptied, if it changed nothing
        # else, as a plain comment doesn't.
        done = await u.client.put(f"/journals/{max(ids)}.json", json={"journal": {"notes": ""}})
        done.raise_for_status()
    return bool(ids)


async def _gitea_issue(u: Undo) -> bool:
    if not (isinstance(u.result, dict) and "number" in u.result):
        return False
    closed = await u.client.patch(
        f"/api/v1/repos/{u.args['repo']}/issues/{u.result['number']}", json={"state": "closed"}
    )
    closed.raise_for_status()
    return True


async def _gitea_review_request(u: Undo) -> bool:
    # Gitea lets only whoever asked (or the reviewer, or a repo owner) take a request back,
    # so it's withdrawn as the requester, as it was made (S4).
    if not u.entry.requester:
        return False
    who = await u.accounts.account("gitea", u.entry.requester)
    if who is None:
        raise KeyError(u.entry.requester)  # no Gitea account: nothing they could ask
    withdrawn = await u.client.request(
        "DELETE",
        f"/api/v1/repos/{u.args['repo']}/pulls/{u.args['number']}/requested_reviewers",
        headers={"Sudo": who},
        json={
            "reviewers": u.args.get("reviewers") or [],
            "team_reviewers": u.args.get("teams") or [],
        },
    )
    withdrawn.raise_for_status()
    return True


async def _gitea_comment(u: Undo) -> bool:
    repo = u.args["repo"]
    # A scheduled run's comment is its bot's (D40): its text, footer and time find it.
    who = await u.accounts.account("gitea", u.entry.requester) if u.entry.requester else None
    if u.entry.requester and who is None:
        return False
    resp = await u.client.get(f"/api/v1/repos/{repo}/issues/{int(u.args['number'])}/comments")
    ids = [
        c["id"]
        for c in resp.raise_for_status().json()
        if (who is None or (c.get("user") or {}).get("login") == who)
        and c.get("body") == u.signed()
        and u.near(c.get("created_at"))
    ]
    if ids:
        done = await u.client.delete(f"/api/v1/repos/{repo}/issues/comments/{max(ids)}")
        done.raise_for_status()
    return bool(ids)


async def _bookstack_comment(u: Undo) -> bool:
    # HTML paragraphs, the last naming the requester; written by the bot (R15c), deleted here
    # as the shared account.
    text = str(u.args["text"])
    body = "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n\n") if p.strip())
    body += f"<p><em>({html.escape(u.credit())})</em></p>"
    filters = {"filter[commentable_type]": "page", "filter[commentable_id]": u.args["page_id"]}
    resp = await u.client.get("/api/comments", params=filters | {"count": 500})
    ids: list[int] = []
    for c in resp.raise_for_status().json()["data"]:
        if not u.near(c.get("created_at")):
            continue
        got = (await u.client.get(f"/api/comments/{c['id']}")).raise_for_status().json()
        if got.get("html") == body:
            ids.append(c["id"])
    if ids:
        (await u.client.delete(f"/api/comments/{max(ids)}")).raise_for_status()
    return bool(ids)


async def _wikijs_comment(u: Undo) -> bool:
    # Wiki.js's GraphQL, through the API key; the comment's markdown ends with the credit.
    async def gql(query: str, **variables: Any) -> dict[str, Any]:
        resp = await u.client.post("/graphql", json={"query": query, "variables": variables})
        body = resp.raise_for_status().json()
        if body.get("errors"):
            raise httpx.HTTPError(f"Wiki.js: {body['errors'][0].get('message')}")
        return body["data"]

    page = (
        await gql("query($id:Int!){pages{single(id:$id){path locale}}}", id=int(u.args["page_id"]))
    )["pages"]["single"]
    body = f"{str(u.args['text']).rstrip()}\n\n*({u.credit()})*"
    found = await gql(
        "query($l:String!,$p:String!){comments{list(locale:$l,path:$p){id content createdAt}}}",
        l=page["locale"],
        p=page["path"],
    )
    ids = [
        c["id"]
        for c in found["comments"]["list"]
        if c.get("content") == body and u.near(c.get("createdAt"))
    ]
    if ids:
        await gql(
            "mutation($id:Int!){comments{delete(id:$id){responseResult{succeeded message}}}}",
            id=max(ids),
        )
    return bool(ids)


UNDO: Mapping[str, Mapping[str, Undoer]] = {
    "redmine": {
        "create_issue": _redmine_issue,
        "add_comment": _redmine_comment,
        "link_issues": _redmine_link,
    },
    "gitea": {
        "create_issue": _gitea_issue,
        "request_review": _gitea_review_request,
        "comment": _gitea_comment,
    },
    "bookstack": {"comment_on_page": _bookstack_comment},
    "wikijs": {"comment_on_page": _wikijs_comment},
}


def undoer(tool: str) -> Undoer | None:
    """The undo for ``<connector>.<tool>``, if evals know one."""
    server, _, short = tool.partition(".")
    return UNDO.get(server, {}).get(short)
