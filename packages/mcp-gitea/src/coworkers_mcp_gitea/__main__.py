"""``coworkers-mcp-gitea``: the server over stdio, read-only, for coding agents that explore the seed
(.agents/mcp/run.sh). It acts as the token's own account: coding-agent clients name no requester.

Environment: ``GITEA_URL`` (default http://localhost:3000) and ``GITEA_TOKEN``.
"""

from __future__ import annotations

import os
import sys

from coworkers_mcp_gitea.server import build_server


def main() -> None:
    token = os.environ.get("GITEA_TOKEN")
    if not token:
        sys.exit("GITEA_TOKEN is not set")
    url = os.environ.get("GITEA_URL", "http://localhost:3000")
    build_server(url, token, read_only=True, own_account=True).run("stdio", show_banner=False)


if __name__ == "__main__":
    main()
