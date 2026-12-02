"""``coworkers-mcp-wikijs``: the server over stdio, read-only, for coding agents that explore the
seed (not wired into .agents/mcp/run.sh yet). It acts as the token's own account: coding-agent clients name no
requester.

Environment: ``WIKIJS_URL`` and ``WIKIJS_TOKEN``.
"""

from __future__ import annotations

import os
import sys

from coworkers_mcp_wikijs.server import build_server


def main() -> None:
    token = os.environ.get("WIKIJS_TOKEN")
    url = os.environ.get("WIKIJS_URL")
    if not (token and url):
        sys.exit("WIKIJS_URL and WIKIJS_TOKEN must be set")
    build_server(url, token, read_only=True, own_account=True).run("stdio", show_banner=False)


if __name__ == "__main__":
    main()
