"""``coworkers-mcp-bookstack``: the server over stdio, read-only, for coding agents that explore the
seed (.agents/mcp/run.sh). It reads as the token's own account: coding-agent clients name no
requester.

Environment: ``BOOKSTACK_URL`` (default http://localhost:6875) and ``BOOKSTACK_TOKEN``
(``<id>:<secret>``).
"""

from __future__ import annotations

import os
import sys

from coworkers_mcp_bookstack.server import build_server


def main() -> None:
    token = os.environ.get("BOOKSTACK_TOKEN")
    if not token:
        sys.exit("BOOKSTACK_TOKEN is not set")
    url = os.environ.get("BOOKSTACK_URL", "http://localhost:6875")
    build_server(url, token, read_only=True, own_account=True).run("stdio", show_banner=False)


if __name__ == "__main__":
    main()
