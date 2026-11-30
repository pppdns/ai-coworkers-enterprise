"""``coworkers-mcp-redmine``: the server over stdio, read-only, for coding agents that explore the seed
(.agents/mcp/run.sh). It acts as the key's own account: coding-agent clients name no requester.

Environment: ``REDMINE_URL`` (default http://localhost:3080) and ``REDMINE_API_KEY``.
"""

from __future__ import annotations

import os
import sys

from coworkers_mcp_redmine.server import build_server


def main() -> None:
    key = os.environ.get("REDMINE_API_KEY")
    if not key:
        sys.exit("REDMINE_API_KEY is not set")
    url = os.environ.get("REDMINE_URL", "http://localhost:3080")
    build_server(url, key, read_only=True, own_account=True).run("stdio", show_banner=False)


if __name__ == "__main__":
    main()
