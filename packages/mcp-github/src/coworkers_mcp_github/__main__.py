"""``coworkers-mcp-github``: the server over stdio, read-only, for coding agents. It acts as the
token's own account (a personal access token), with no check of its own: coding-agent clients
name no requester.

Environment: ``GITHUB_TOKEN``, and optionally ``GITHUB_URL`` (default ``https://api.github.com``)
and ``GITHUB_ORG`` (where repo search looks).
"""

from __future__ import annotations

import os
import sys

from coworkers_mcp_github.server import DEFAULT_API, build_server


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("GITHUB_TOKEN must be set")
    url = os.environ.get("GITHUB_URL") or DEFAULT_API
    server = build_server(
        url, token, org=os.environ.get("GITHUB_ORG"), read_only=True, own_account=True
    )
    server.run("stdio", show_banner=False)


if __name__ == "__main__":
    main()
