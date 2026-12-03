"""Writes ``operations.json``: the GitHub REST operations the connector calls, as GitHub's own
OpenAPI description gives them (R19a), so the stubbed tests can check every request and stubbed
answer against GitHub's API without reaching it.

For each operation it keeps the success status, the names of its query parameters and request
body fields, and the names of its answer's fields (an array's items'). Run it after changing
``OPERATIONS`` or moving the pin, with the description downloaded from the pinned commit:

    curl -sSo /tmp/api.github.com.json \\
      https://raw.githubusercontent.com/github/rest-api-description/$PIN/descriptions/api.github.com/api.github.com.json
    uv run python -I packages/mcp-github/tests/api/make_subset.py /tmp/api.github.com.json
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

# github/rest-api-description, main on 2026-11-25 (a week old when pinned, as dependencies are).
PIN = "24ad2324873619c2865a0b7e4533b63ef3484832"
OPERATIONS = [
    "GET /app",
    "GET /orgs/{org}/installation",
    "POST /app/installations/{installation_id}/access_tokens",
    "GET /users/{username}",
    "GET /search/repositories",
    "GET /repos/{owner}/{repo}",
    "GET /repos/{owner}/{repo}/collaborators/{username}/permission",
    "GET /repos/{owner}/{repo}/contents/{path}",
    "GET /repos/{owner}/{repo}/pulls",
    "GET /repos/{owner}/{repo}/pulls/{pull_number}",
    "GET /repos/{owner}/{repo}/pulls/{pull_number}/reviews",
    "POST /repos/{owner}/{repo}/pulls/{pull_number}/requested_reviewers",
    "PUT /repos/{owner}/{repo}/pulls/{pull_number}/merge",
    "GET /repos/{owner}/{repo}/issues/{issue_number}",
    "PATCH /repos/{owner}/{repo}/issues/{issue_number}",
    "POST /repos/{owner}/{repo}/issues",
    "POST /repos/{owner}/{repo}/issues/{issue_number}/comments",
    "GET /orgs/{org}/teams/{team_slug}",
    "GET /orgs/{org}/teams/{team_slug}/members",
    "GET /orgs/{org}/teams/{team_slug}/memberships/{username}",
    "GET /orgs/{org}/memberships/{username}",
]


def _resolve(spec: dict[str, Any], node: Any) -> Any:
    while isinstance(node, dict) and "$ref" in node:
        target: Any = spec
        for part in node["$ref"].lstrip("#/").split("/"):
            target = target[part]
        node = target
    return node


def _fields(spec: dict[str, Any], schema: Any) -> list[str]:
    """The field names an object schema allows: its own, its parts' (allOf, anyOf, oneOf), or,
    for an array, its items'."""
    schema = _resolve(spec, schema)
    if not isinstance(schema, dict):
        return []
    if schema.get("type") == "array":
        return _fields(spec, schema.get("items"))
    names = set((schema.get("properties") or {}).keys())
    for key in ("allOf", "anyOf", "oneOf"):
        for part in schema.get(key) or []:
            names |= set(_fields(spec, part))
    return sorted(names)


def main(path: str) -> None:
    raw = Path(path).read_bytes()
    spec = json.loads(raw)
    out: dict[str, Any] = {"pin": PIN, "sha256": hashlib.sha256(raw).hexdigest(), "operations": {}}
    for op in OPERATIONS:
        method, route = op.split(" ", 1)
        found = spec["paths"][route][method.lower()]
        params = [_resolve(spec, p) for p in found.get("parameters") or []]
        body = _resolve(spec, found.get("requestBody")) or {}
        body_schema = ((body.get("content") or {}).get("application/json") or {}).get("schema")
        status = min(code for code in found["responses"] if code.startswith("2"))
        answer = _resolve(spec, found["responses"][status])
        answer_schema = ((answer.get("content") or {}).get("application/json") or {}).get("schema")
        out["operations"][op] = {
            "status": int(status),
            "query": sorted(p["name"] for p in params if p.get("in") == "query"),
            "body": _fields(spec, body_schema),
            "answer": _fields(spec, answer_schema),
        }
    target = Path(__file__).with_name("operations.json")
    target.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(f"wrote {len(OPERATIONS)} operations to {target}")  # noqa: T201 - a script


if __name__ == "__main__":
    main(sys.argv[1])
