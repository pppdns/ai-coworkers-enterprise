"""Redmine's content (connector ``redmine``, type tickets; R7c): tickets with their journals,
status and assignee changes, relations and the private flag, backdated.

``build`` lists every ticket in the order the tracker numbers them (``Content.all_tickets``),
rendered, with the state it was filed in: the first status and assignee are the ticket's own
unless its journal changes them. ``write`` copies that into the container and runs
``redmine_content.rb`` through ``rails runner``, which makes each record with its own times
and stops if a ticket doesn't get its planned number. ``verify`` reads every ticket back
through the API with its journal and relations, and probes who can see a private ticket.
"""

from __future__ import annotations

import json
from importlib import resources
from typing import Any

import httpx

from coworkers_devseed.content import Content, at, canonical
from coworkers_devseed.model import Ticket
from coworkers_devseed.seeders.base import THROWAWAY, Probe, check
from coworkers_devseed.stack import ADMIN_LOGIN, ADMIN_PASSWORD, TOOLS, exec_in, pipe_in
from coworkers_devseed.structure import Structure

INSIDE = "/tmp/seed-tickets.json"  # noqa: S108 - inside the tool's container, which nothing shares
STATUSES = {"new": "New", "in_progress": "In Progress", "waiting": "Feedback",
            "resolved": "Resolved", "closed": "Closed", "rejected": "Rejected"}  # fmt: skip
PRIORITIES = {"low": "Low", "normal": "Normal", "high": "High", "urgent": "Urgent"}
TRACKERS = {"bug": "Bug", "feature": "Feature", "task": "Task", "support": "Support",
            "request": "Request"}  # fmt: skip
CLOSED = {"closed", "rejected"}  # the default data's closed statuses


def _urls() -> dict[str, str]:
    return {t.connector: t.url for t in TOOLS.values()}


def _stamp(c: Content, offset: int) -> str:
    return at(c.day, offset).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ticket(c: Content, s: Structure, t: Ticket) -> dict[str, Any]:
    def text(value: str) -> str:
        return c.render(value.strip(), "tickets", _urls())

    assigned_later = any(e.assignee for e in t.journal)
    status_later = any(e.status for e in t.journal)
    return {
        "key": t.key,
        "number": c.links[t.key].number,
        "project": t.project,
        "tracker": TRACKERS[t.tracker],
        "subject": text(t.subject),
        "description": text(t.description),
        "by": s.login(t.by),
        "at": _stamp(c, t.at),
        "priority": PRIORITIES[t.priority],
        "private": t.audience == "private",
        "first_status": STATUSES["new" if status_later else t.status],
        "first_assignee": None if assigned_later or not t.assignee else s.login(t.assignee),
        "status": STATUSES[t.status],
        "assignee": s.login(t.assignee) if t.assignee else None,
        "journal": [
            {
                "by": s.login(e.by),
                "at": _stamp(c, e.at),
                "text": text(e.text),
                "status": STATUSES[e.status] if e.status else None,
                "assignee": s.login(e.assignee) if e.assignee else None,
            }
            for e in t.journal
        ],
    }


def _data(c: Content, s: Structure) -> dict[str, Any]:
    """The tickets with everyone by their Redmine login (``s`` is Redmine's view, R11)."""
    tickets = c.all_tickets()
    return {
        "tickets": [_ticket(c, s, t) for t in tickets],
        "relations": [
            {"from": t.key, "to": link.to, "kind": link.kind} for t in tickets for link in t.links
        ],
    }


def build(c: Content, s: Structure) -> bytes:
    return canonical({"org": s.org, **_data(c, s)})


def write(c: Content, s: Structure) -> str:
    data = _data(c, s)
    if not data["tickets"]:
        return "nothing to write"
    pipe_in("redmine", json.dumps(data).encode(), "sh", "-c", f"cat > {INSIDE}")
    script = resources.files("coworkers_devseed").joinpath("redmine_content.rb").read_text()
    out = exec_in("redmine", "bundle", "exec", "rails", "runner", "-",
                  env={"SEED_TICKETS": INSIDE}, input=script)  # fmt: skip
    exec_in("redmine", "rm", "-f", INSIDE)
    done = [line for line in out.splitlines() if line.startswith("tickets written")]
    return done[-1] if done else "tickets written"


def unlink(relation_id: int, since: str) -> bool:
    """Takes back a link an eval case made, with the journal entries and "updated" times it
    changed, so ``verify`` finds the tickets as the seed wrote them (R14). ``since`` (ISO 8601)
    is the earliest time the link's entries can have; False if the link was already gone."""
    script = resources.files("coworkers_devseed").joinpath("redmine_unlink.rb").read_text()
    out = exec_in("redmine", "bundle", "exec", "rails", "runner", "-",
                  env={"UNLINK_RELATION": str(relation_id), "UNLINK_SINCE": since},
                  input=script)  # fmt: skip
    return "undone" in out.split()


# Verifying


def _client(who: str | None = None) -> httpx.Client:
    headers = {"X-Redmine-Switch-User": who} if who else {}
    return httpx.Client(
        base_url=TOOLS["redmine"].url, auth=(ADMIN_LOGIN, ADMIN_PASSWORD), headers=headers,
        timeout=60,
    )  # fmt: skip


def _lf(text: str | None) -> str:
    return (text or "").replace("\r\n", "\n")  # the tool keeps text with CRLF line ends


def _utc(value: str | None) -> str | None:
    return value.replace(".000Z", "Z") if value else None


def verify(c: Content, s: Structure) -> tuple[list[str], list[Probe]]:
    """Every ticket as the files say: its number, fields, times, journal and relations, and
    no ticket nobody wrote outside the contract tests' project."""
    diffs: list[str] = []
    data = _data(c, s)
    with _client() as http:
        logins = _logins(http, s)
        # Every ticket but the contract tests' (scripts/test-layer), in their own project.
        total = check(
            http.get("/issues.json", params={"status_id": "*", "limit": 1}), "issues"
        ).json()["total_count"]
        tests = http.get(
            "/issues.json", params={"project_id": THROWAWAY, "status_id": "*", "limit": 1}
        )
        if tests.status_code != 404:
            total -= check(tests, f"issues in {THROWAWAY}").json()["total_count"]
        if total != len(data["tickets"]):
            diffs.append(f"~ tickets: the tracker has {total}, the files {len(data['tickets'])}")
        for want in data["tickets"]:
            diffs += _verify_ticket(http, logins, want, data)
    return diffs, _probes(c, s, data)


def _logins(http: httpx.Client, s: Structure) -> dict[int, str]:
    out = {}
    for p in s.accounts("tickets"):
        found = check(http.get("/users.json", params={"name": p.login, "status": "*"}), p.login)
        for u in found.json()["users"]:
            if u["login"] == p.login:
                out[u["id"]] = p.login
    return out


def _recorded(want: dict[str, Any]) -> list[tuple[str, str, str]]:
    """The journal entries the tracker keeps: (author, time, text) of each with a comment or a
    change; one that changes nothing isn't recorded."""
    status, assignee, out = want["first_status"], want["first_assignee"], []
    for e in want["journal"]:
        changed = (e["status"] and e["status"] != status) or (
            e["assignee"] and e["assignee"] != assignee
        )
        status, assignee = e["status"] or status, e["assignee"] or assignee
        if e["text"] or changed:
            out.append((e["by"], e["at"], e["text"]))
    return out


def _verify_ticket(
    http: httpx.Client, logins: dict[int, str], want: dict[str, Any], data: dict[str, Any]
) -> list[str]:
    numbers = {t["key"]: t["number"] for t in data["tickets"]}
    recorded = _recorded(want)
    n, where = want["number"], f"ticket #{want['number']} ({want['key']})"
    resp = http.get(f"/issues/{n}.json", params={"include": "journals,relations"})
    if resp.status_code == 404:
        return [f"- {where}: missing"]
    got = check(resp, where).json()["issue"]

    def who(field: dict[str, Any] | None) -> str | None:
        return logins.get(field["id"], f"id {field['id']}") if field else None

    expect = {
        "project": want["project"], "tracker": want["tracker"], "subject": want["subject"],
        "description": want["description"], "author": want["by"], "status": want["status"],
        "priority": want["priority"], "assignee": want["assignee"], "private": want["private"],
        "created_on": want["at"], "updated_on": recorded[-1][1] if recorded else want["at"],
    }  # fmt: skip
    project = check(http.get(f"/projects/{got['project']['id']}.json"), where).json()["project"]
    actual = {
        "project": project["identifier"], "tracker": got["tracker"]["name"],
        "subject": got["subject"], "description": _lf(got["description"]),
        "author": who(got["author"]), "status": got["status"]["name"],
        "priority": got["priority"]["name"], "assignee": who(got.get("assigned_to")),
        "private": got.get("is_private", False), "created_on": _utc(got["created_on"]),
        "updated_on": _utc(got["updated_on"]),
    }  # fmt: skip
    diffs = [
        f"~ {where}: {k} is {actual[k]!r}, the files {v!r}"
        for k, v in expect.items()
        if actual[k] != v
    ]
    journal = [
        (who(j["user"]), _utc(j["created_on"]), _lf(j.get("notes")))
        for j in got.get("journals", [])
    ]
    expected = recorded
    if journal != expected:
        diffs.append(f"~ {where}: journal {journal}, the files {expected}")
    planned = sorted(
        (r["kind"], numbers[r["to"]]) for r in data["relations"] if r["from"] == want["key"]
    )  # its own links; the other side's show too
    have = sorted(
        (r["relation_type"], r["issue_to_id"]) for r in got.get("relations", [])
        if r["issue_id"] == n
    )  # fmt: skip
    if have != planned:
        diffs.append(f"~ {where}: relations {have}, the files {planned}")
    return diffs


def _probes(c: Content, s: Structure, data: dict[str, Any]) -> list[Probe]:
    """For the first private ticket, its author sees it and someone outside it doesn't."""
    first = next((t for t in data["tickets"] if t["private"]), None)
    if first is None:
        return []
    inside = {first["by"], first["assignee"]} | set(
        next(t.members for t in s.teams if t.key == _owner(c, first["project"]))
    )
    outsider = next(p.login for p in s.accounts("tickets") if p.active and p.login not in inside)
    out = []
    for who, expect in ((first["by"], True), (outsider, False)):
        with _client(who) as http:
            resp = http.get(f"/issues/{first['number']}.json")
        out.append(Probe(f"private ticket {first['key']}", who, expect, resp.status_code == 200))
    return out


def _owner(c: Content, project: str) -> str:
    return next(p.owner for p in c.places.projects if p.key == project)


__all__ = ["build", "verify", "write"]
