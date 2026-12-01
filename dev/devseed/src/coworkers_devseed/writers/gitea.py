"""Gitea's content (connector ``gitea``, type git; R7b): each repo's history, branches and PRs
with their reviews and comments, backdated through ``gitea restore-repo``.

For each repo with content, ``write`` builds the history in a local git repo: the main branch's
commits from every content file merged by time, each PR's branch cut from the main branch at
its first commit, and a merge commit for each merged PR, every commit dated in its author's
time zone. It writes that as the tool's own dump format (a bare repo plus ``repo.yml``,
``pull_request.yml``, ``reviews/<n>.yml`` and ``comments/<n>.yml``) and restores it over the
structure's empty repo, which it deletes first. The restore keeps every time and, since the
dump's ``original_url`` is the tool's own, every author. Then:

- the structure seeder runs again, giving the new repo back its privacy, teams and
  collaborators;
- a narrow SQL update sets what the restore can't: each merged PR's merger (it records the
  admin) and the repo's creation time (its first commit's, not today).

Requested reviewers are review requests in the dump; comments with a ``path`` are a review's
code comments. ``verify`` builds the same history again and compares every branch tip, PR,
review and comment with the tool.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import tarfile
import tempfile
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import yaml

from coworkers_devseed.content import Content, at, canonical
from coworkers_devseed.model import Commit, PullRequest
from coworkers_devseed.seeders import gitea as structure_seeder
from coworkers_devseed.seeders.base import Changes, Probe, check
from coworkers_devseed.stack import ADMIN_LOGIN, ADMIN_PASSWORD, TOOLS, StackError, exec_in, pipe_in
from coworkers_devseed.structure import Structure

INSIDE = "/tmp/seed-git"  # noqa: S108 - inside the tool's container, which nothing shares
# The API names the dump's review states differently.
API_STATES = {
    "APPROVED": "APPROVED",
    "CHANGES_REQUESTED": "REQUEST_CHANGES",
    "COMMENTED": "COMMENT",
}
REVIEW_STATES = {"approved": "APPROVED", "changes_requested": "CHANGES_REQUESTED",
                 "comment": "COMMENTED"}  # fmt: skip


def _urls() -> dict[str, str]:
    return {t.connector: t.url for t in TOOLS.values()}


# The plan: what each repo holds, rendered, from the files alone


def _commit(c: Content, s: Structure, commit: Commit, repo: str) -> dict[str, Any]:
    p = s.person(commit.by)
    return {
        "by": p.login,
        "name": p.name,
        "email": p.email,
        "tz": p.tz,
        "at": commit.at,
        "message": c.render(commit.message.strip(), "git", _urls(), repo=repo),
        "files": [
            {
                "path": f.path,
                "text": None if f.text is None else c.render(f.text, "git", _urls(), repo=repo),
            }
            for f in commit.files
        ],
    }


def _main_commits(c: Content, repo: str) -> list[Commit]:
    found = [
        (commit.at, i, j, k, commit)
        for i, f in enumerate(c.git)
        for j, h in enumerate(f.repos)
        if h.repo == repo
        for k, commit in enumerate(h.commits)
    ]
    return [commit for *_, commit in sorted(found, key=lambda x: x[:4])]


def _pull(c: Content, s: Structure, n: int, pr: PullRequest) -> dict[str, Any]:
    def text(value: str) -> str:
        return c.render(value.strip(), "git", _urls(), repo=pr.repo)

    activity = [pr.at, *(r.at for r in pr.reviews), *(x.at for x in pr.comments)]
    activity += [x.at for x in pr.commits]
    if pr.closed_at is not None:
        activity.append(pr.closed_at)
    return {
        "number": n,
        "key": pr.key,
        "title": text(pr.title),
        "body": text(pr.body),
        "by": s.login(pr.by),
        "at": pr.at,
        "updated": max(activity),
        "branch": pr.branch,
        "base": "main",
        "state": pr.state,
        "closed_at": pr.closed_at,
        "merged_by": s.login(pr.merged_by) if pr.merged_by else None,
        "reviewers": [s.login(r) for r in pr.reviewers],
        "reviews": [
            {"by": s.login(r.by), "at": r.at, "state": REVIEW_STATES[r.state], "body": text(r.body)}
            for r in pr.reviews
        ],
        "comments": [
            {"by": s.login(x.by), "at": x.at, "text": text(x.text), "path": x.path, "line": x.line}
            for x in pr.comments
        ],
    }


def _plan(c: Content, s: Structure) -> dict[str, Any]:
    """Per repo with content: its steps in time order, and its PRs."""
    plan: dict[str, Any] = {}
    for repo in c.places.repos:
        main = _main_commits(c, repo.key)
        prs = c.prs(repo.key)
        if not main and not prs:
            continue
        if not main or (prs and min(x.at for pr in prs for x in pr.commits) < main[0].at):
            raise StackError(f"git: {repo.key} has a PR before its first commit on main")
        steps: list[tuple[int, int, int, dict[str, Any]]] = []
        for k, commit in enumerate(main):
            steps.append((commit.at, 0, k, {"do": "commit", "branch": "main",
                                            **_commit(c, s, commit, repo.key)}))  # fmt: skip
        for n, pr in enumerate(prs, start=1):
            for k, commit in enumerate(pr.commits):
                step = {"do": "commit", "branch": pr.branch, "pr": n, "first": k == 0,
                        **_commit(c, s, commit, repo.key)}  # fmt: skip
                steps.append((commit.at, 1, n * 1000 + k, step))
            if pr.state == "merged" and pr.closed_at is not None and pr.merged_by is not None:
                p = s.person(pr.merged_by)
                title = c.render(pr.title.strip(), "git", _urls(), repo=repo.key)
                message = f"Merge pull request '{title}' (#{n}) from {pr.branch} into main"
                step = {"do": "merge", "branch": pr.branch, "base": "main", "pr": n,
                        "by": p.login, "name": p.name, "email": p.email, "tz": p.tz,
                        "at": pr.closed_at, "message": message}  # fmt: skip
                steps.append((pr.closed_at, 2, n, step))
        plan[repo.key] = {
            "description": repo.description,
            "steps": [step for *_, step in sorted(steps, key=lambda x: x[:3])],
            "pulls": [_pull(c, s, n, pr) for n, pr in enumerate(prs, start=1)],
        }
    return plan


def build(c: Content, s: Structure) -> bytes:
    return canonical({"day": c.day.isoformat(), "org": s.org, "repos": _plan(c, s)})


# Building a repo's history with git


def _when(c: Content, offset: int, tz: str) -> str:
    return at(c.day, offset).astimezone(ZoneInfo(tz)).isoformat()


class _Git:
    """A scratch repo, with no user or system config (no signing, no hooks)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(path.parent),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "LC_ALL": "C",
        }

    def __call__(self, *args: str, env: dict[str, str] | None = None) -> str:
        cmd = ["git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args]
        done = subprocess.run(  # noqa: S603 - git with our own arguments
            cmd, cwd=self.path, env={**self.env, **(env or {})}, capture_output=True, text=True,
            check=False,
        )  # fmt: skip
        if done.returncode != 0:  # a merge conflict is reported on stdout
            why = (done.stderr + done.stdout).strip()[-1000:]
            raise StackError(f"`git {' '.join(args)}` failed in {self.path.name}: {why}")
        return done.stdout.strip()


def _who(c: Content, step: dict[str, Any]) -> dict[str, str]:
    when = _when(c, step["at"], step["tz"])
    return {
        "GIT_AUTHOR_NAME": step["name"], "GIT_AUTHOR_EMAIL": step["email"], "GIT_AUTHOR_DATE": when,
        "GIT_COMMITTER_NAME": step["name"], "GIT_COMMITTER_EMAIL": step["email"],
        "GIT_COMMITTER_DATE": when,
    }  # fmt: skip


def _history(c: Content, repo: dict[str, Any], work: Path) -> dict[str, Any]:
    """Build the repo in ``work``; each PR's base and head commits and merge commit, and the
    branches left at the end."""
    work.mkdir(parents=True)
    git = _Git(work)
    git("init", "-q", "-b", "main")
    shas: dict[int, dict[str, str]] = {}
    for step in repo["steps"]:
        if step["do"] == "merge":
            git("checkout", "-q", step["base"])
            git("merge", "-q", "--no-ff", "-m", step["message"], step["branch"], env=_who(c, step))
            shas[step["pr"]]["merge"] = git("rev-parse", "HEAD")
            continue
        branch = step["branch"]
        if step.get("first"):
            base = git("rev-parse", "main")
            shas[step["pr"]] = {"base": base}
            git("checkout", "-q", "-B", branch, base)
        elif shas or branch != "main" or git("branch", "--list", "main"):
            git("checkout", "-q", branch)  # (main is checked out, unborn, before its first commit)
        for f in step["files"]:
            path = work / f["path"]
            if f["text"] is None:
                git("rm", "-q", "--", f["path"])
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f["text"])
            git("add", "--", f["path"])
        git("commit", "-q", "--allow-empty", "-m", step["message"], env=_who(c, step))
        if "pr" in step:
            shas[step["pr"]]["head"] = git("rev-parse", "HEAD")
    git("checkout", "-q", "main")
    for pull in repo["pulls"]:
        if pull["state"] == "merged":
            git("branch", "-q", "-D", pull["branch"])  # deleted after the merge, as usual
    branches = {
        line.split()[1]: line.split()[0]
        for line in git(
            "for-each-ref", "--format=%(objectname) %(refname:short)", "refs/heads"
        ).splitlines()
    }
    return {"prs": shas, "branches": branches}


# The dump the tool restores


class _Dumper(yaml.SafeDumper):
    pass


def _timestamp(dumper: yaml.SafeDumper, value: datetime) -> yaml.Node:
    # The tool's YAML reader takes RFC 3339 timestamps, unquoted
    return dumper.represent_scalar(
        "tag:yaml.org,2002:timestamp", value.strftime("%Y-%m-%dT%H:%M:%SZ")
    )


_Dumper.add_representer(datetime, _timestamp)


def _dump_yaml(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(value, Dumper=_Dumper, sort_keys=False, allow_unicode=True))


def _dump(
    c: Content, org: str, key: str, repo: dict[str, Any], ids: dict[str, int], out: Path
) -> dict[str, Any]:
    """Write the tool's dump of the repo into ``out``; the history's commits."""
    work = out.parent / f"{key}-work"
    built = _history(c, repo, work)
    git = _Git(work)
    _Git(out.parent)("clone", "-q", "--bare", str(work), str(out / "git"))
    url = TOOLS["gitea"].url.rstrip("/")
    _dump_yaml(out / "repo.yml", {
        "name": key, "owner": org, "is_private": "false", "is_mirror": "false",
        "description": repo["description"], "original_url": f"{url}/{org}/{key}",
        "default_branch": "main",
    })  # fmt: skip

    def person(login: str) -> dict[str, Any]:
        return {"poster_id": ids[login], "poster_name": login, "poster_email": ""}

    def t(offset: int) -> datetime:
        return at(c.day, offset)

    pulls = []
    for pull in repo["pulls"]:
        n = pull["number"]
        sha = built["prs"][n]
        (out / "patches").mkdir(exist_ok=True)
        patch = git("format-patch", "--stdout", f"{sha['base']}..{sha['head']}")
        (out / "patches" / f"{n}.patch").write_text(patch + "\n")
        merged = pull["state"] == "merged"
        closed = t(pull["closed_at"]) if pull["closed_at"] is not None else None
        side = {"repo_name": key, "owner_name": org, "clone_url": ""}
        pulls.append({
            "number": n, "title": pull["title"], **person(pull["by"]), "content": pull["body"],
            "state": "open" if pull["state"] == "open" else "closed",
            "created": t(pull["at"]), "updated": t(pull["updated"]), "closed": closed,
            "merged": merged, "merged_time": closed if merged else None,
            "merge_commit_sha": sha.get("merge", ""),
            "head": {"ref": pull["branch"], "sha": sha["head"], **side},
            "base": {"ref": pull["base"], "sha": sha["base"], **side},
            "patch_url": f"patches/{n}.patch", "foreignindex": n, "is_locked": False,
        })  # fmt: skip
        reviews = [
            {"id": 0, "issue_index": n, "reviewer_id": ids[who], "reviewer_name": who,
             "official": False, "commit_id": "", "content": "", "created_at": t(pull["at"]),
             "state": "REQUEST_REVIEW"}
            for who in pull["reviewers"]
        ]  # fmt: skip
        for r in pull["reviews"]:
            reviews.append({
                "id": 0, "issue_index": n, "reviewer_id": ids[r["by"]], "reviewer_name": r["by"],
                "official": r["state"] != "COMMENTED", "commit_id": sha["head"],
                "content": r["body"], "created_at": t(r["at"]), "state": r["state"],
            })  # fmt: skip
        comments = []
        for x in pull["comments"]:
            if x["path"] is None:
                comments.append({
                    "issue_index": n, "index": len(comments) + 1, "comment_type": "comment",
                    **person(x["by"]), "created": t(x["at"]), "updated": t(x["at"]),
                    "content": x["text"],
                })  # fmt: skip
                continue
            reviews.append({
                "id": 0, "issue_index": n, "reviewer_id": ids[x["by"]], "reviewer_name": x["by"],
                "official": False, "commit_id": sha["head"], "content": "",
                "created_at": t(x["at"]), "state": "COMMENTED",
                "comments": [{
                    "content": x["text"], "tree_path": x["path"], "line": x["line"],
                    "position": 0, "commit_id": sha["head"], "poster_id": ids[x["by"]],
                    "created_at": t(x["at"]), "updated_at": t(x["at"]),
                }],
            })  # fmt: skip
        if reviews:
            _dump_yaml(out / "reviews" / f"{n}.yml", reviews)
        if comments:
            _dump_yaml(out / "comments" / f"{n}.yml", comments)
    if pulls:
        _dump_yaml(out / "pull_request.yml", pulls)
    return built


# Writing


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=f"{TOOLS['gitea'].url}/api/v1", auth=(ADMIN_LOGIN, ADMIN_PASSWORD), timeout=120
    )


def _ids(http: httpx.Client, s: Structure) -> dict[str, int]:
    ids = {}
    for p in s.accounts("git"):
        ids[p.login] = check(http.get(f"/users/{p.login}"), f"user {p.login}").json()["id"]
    return ids


def _tar(path: Path) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        tar.add(path, arcname=".")
    return buf.getvalue()


def _sql(statement: str) -> str:
    """Run SQL in the tool's database. Every value in it comes from the seed's own files and
    the tool's IDs, checked by the seed check (keys and logins are lowercase words)."""
    return exec_in(  # on standard input: a long write would pass the argument limit
        "gitea-db", "psql", "-U", "gitea", "-d", "gitea", "-v", "ON_ERROR_STOP=1", "-qAt",
        input=statement,
    )  # fmt: skip


def write(c: Content, s: Structure) -> str:
    """Restore every repo with content over the structure's empty one; what it wrote."""
    plan = _plan(c, s)
    if not plan:
        return "nothing to write"
    if not re.fullmatch(r"[a-z0-9-]+", s.org):  # it goes into SQL below
        raise StackError(f"gitea: the organization {s.org!r} isn't a plain key")
    http = _client()
    try:
        ids = _ids(http, s)
        with tempfile.TemporaryDirectory() as tmp:
            for key, repo in plan.items():
                out = Path(tmp) / key
                _dump(c, s.org, key, repo, ids, out)
                resp = http.delete(f"/repos/{s.org}/{key}")
                if resp.status_code not in (204, 404):
                    check(resp, f"delete repo {key}")
                target = f"{INSIDE}/{key}"
                pipe_in("gitea", _tar(out), "sh", "-c",
                        f"rm -rf {target} && mkdir -p {target} && tar -x -C {target}",
                        user="git")  # fmt: skip
                exec_in("gitea", "gitea", "restore-repo", "--repo_dir", target,
                        "--owner_name", s.org, "--repo_name", key, user="git")  # fmt: skip
        exec_in("gitea", "rm", "-rf", INSIDE, user="git")
    finally:
        http.close()
    structure_seeder.seed(s, Changes())  # privacy, teams and collaborators of the new repos
    _fix_times_and_mergers(c, s, plan)
    prs = sum(len(r["pulls"]) for r in plan.values())
    commits = sum(1 for r in plan.values() for step in r["steps"] if step["do"] == "commit")
    return f"restored {len(plan)} repos, {commits} commits, {prs} PRs"


def _fix_times_and_mergers(c: Content, s: Structure, plan: dict[str, Any]) -> None:
    lines = []
    for key, repo in plan.items():
        first = at(c.day, repo["steps"][0]["at"])
        last = max([at(c.day, step["at"]) for step in repo["steps"]] +
                   [at(c.day, p["updated"]) for p in repo["pulls"]])  # fmt: skip
        where = f"owner_name = '{s.org}' AND lower_name = '{key}'"
        lines.append(
            f"UPDATE repository SET created_unix = {int(first.timestamp())}, "  # noqa: S608 - see _sql
            f"updated_unix = {int(last.timestamp())} WHERE {where};"
        )
        for pull in repo["pulls"]:
            if pull["merged_by"] is None:
                continue
            lines.append(
                'UPDATE pull_request SET merger_id = (SELECT id FROM "user" WHERE lower_name = '  # noqa: S608 - see _sql
                f"'{pull['merged_by']}') WHERE base_repo_id = (SELECT id FROM repository WHERE "
                f'{where}) AND "index" = {pull["number"]};'
            )
    _sql("BEGIN; " + " ".join(lines) + " COMMIT;")


# Verifying


def _pages(http: httpx.Client, path: str, **params: Any) -> Iterator[dict[str, Any]]:
    page = 1
    while True:
        items = check(http.get(path, params={**params, "page": page, "limit": 50}), path).json()
        yield from items
        if len(items) < 50:
            return
        page += 1


def _iso(c: Content, offset: int | None) -> str | None:
    return None if offset is None else at(c.day, offset).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc(value: str | None) -> str | None:
    if not value:
        return None
    return datetime.fromisoformat(value).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")


def verify(c: Content, s: Structure) -> tuple[list[str], list[Probe]]:
    """Each repo's branches and PRs as the files say: the same commits (built again here),
    PR authors, states, times, mergers, reviews and comments."""
    diffs: list[str] = []
    plan = _plan(c, s)
    http = _client()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            for key, repo in plan.items():
                built = _history(c, repo, Path(tmp) / key)
                diffs += _verify_repo(c, s, http, key, repo, built)
    finally:
        http.close()
    return diffs, []


def _verify_repo(
    c: Content, s: Structure, http: httpx.Client, key: str, repo: dict[str, Any], built: Any
) -> list[str]:
    diffs = []
    base = f"/repos/{s.org}/{key}"
    info = check(http.get(base), f"repo {key}").json()
    first = _iso(c, repo["steps"][0]["at"])
    last = max([step["at"] for step in repo["steps"]] + [p["updated"] for p in repo["pulls"]])
    times = (_utc(info["created_at"]), _utc(info["updated_at"]))
    if times != (first, _iso(c, last)):
        diffs.append(
            f"~ repo {key}: created and updated {times}, the files {(first, _iso(c, last))}"
        )
    have = {b["name"]: b["commit"]["id"] for b in _pages(http, f"{base}/branches")}
    if have != built["branches"]:
        diffs.append(f"~ repo {key}: branches {have}, the files build {built['branches']}")
    pulls = {p["number"]: p for p in _pages(http, f"{base}/pulls", state="all")}
    for want in repo["pulls"]:
        n = want["number"]
        listed = pulls.pop(n, None)
        where = f"PR {key}#{n} ({want['key']})"
        if listed is None:
            diffs.append(f"- {where}: missing")
            continue
        got = check(http.get(f"{base}/pulls/{n}"), where).json()  # the list leaves out merged_by
        sha = built["prs"][n]
        expect = {
            "title": want["title"], "body": want["body"], "user": want["by"],
            "state": "open" if want["state"] == "open" else "closed",
            "merged": want["state"] == "merged", "merged_by": want["merged_by"],
            "created_at": _iso(c, want["at"]), "closed_at": _iso(c, want["closed_at"]),
            "merged_at": _iso(c, want["closed_at"]) if want["state"] == "merged" else None,
            "head": sha["head"], "merge_commit": sha.get("merge"),
        }  # fmt: skip
        actual = {
            "title": got["title"], "body": got["body"], "user": got["user"]["login"],
            "state": got["state"], "merged": got["merged"],
            "merged_by": (got.get("merged_by") or {}).get("login"),
            "created_at": _utc(got["created_at"]), "closed_at": _utc(got.get("closed_at")),
            "merged_at": _utc(got.get("merged_at")), "head": got["head"]["sha"],
            "merge_commit": got.get("merge_commit_sha"),
        }  # fmt: skip
        for field, value in expect.items():
            if actual[field] != value:
                diffs.append(f"~ {where}: {field} is {actual[field]!r}, the files {value!r}")
        reviews = []
        for r in _pages(http, f"{base}/pulls/{n}/reviews"):
            if r["state"] == "REQUEST_REVIEW":
                continue
            code = []
            if r.get("comments_count"):
                path = f"{base}/pulls/{n}/reviews/{r['id']}/comments"
                code = [(x["path"], x["body"]) for x in check(http.get(path), path).json()]
            reviews.append(
                (r["user"]["login"], r["state"], r["body"], _utc(r["submitted_at"]), code)
            )
        want_reviews = [
            (r["by"], API_STATES[r["state"]], r["body"], _iso(c, r["at"]), [])
            for r in want["reviews"]
        ]
        want_reviews += [
            (x["by"], "COMMENT", "", _iso(c, x["at"]), [(x["path"], x["text"])])
            for x in want["comments"]
            if x["path"]
        ]
        if sorted(reviews, key=str) != sorted(want_reviews, key=str):
            diffs.append(f"~ {where}: reviews {reviews}, the files {want_reviews}")
        # The tool lists as requested both open requests and everyone who reviewed, a code
        # comment included.
        requested = sorted(u["login"] for u in got.get("requested_reviewers") or [])
        reviewed = {r[0] for r in want_reviews}
        expect_requested = sorted(set(want["reviewers"]) | reviewed)
        if requested != expect_requested:
            diffs.append(
                f"~ {where}: requested reviewers {requested}, the files {expect_requested}"
            )
        # The files request people only; a team's request is someone else's (an eval's, a demo's).
        if teams := sorted(t["name"] for t in got.get("requested_reviewers_teams") or []):
            diffs.append(f"~ {where}: requested teams {teams}, the files none")
        comments = [
            (x["user"]["login"], x["body"], _utc(x["created_at"]))
            for x in _pages(http, f"{base}/issues/{n}/comments")
        ]
        want_comments = [
            (x["by"], x["text"], _iso(c, x["at"])) for x in want["comments"] if x["path"] is None
        ]
        if sorted(comments, key=str) != sorted(want_comments, key=str):
            diffs.append(f"~ {where}: comments {comments}, the files {want_comments}")
    for n in pulls:
        diffs.append(f"+ PR {key}#{n}: nobody wrote it")
    return diffs


__all__ = ["build", "verify", "write"]
