"""``coworkers-mcp-linear``: the server over stdio, read-only, for coding agents. It acts as the
key's own account (a personal API key), with no check of its own: coding-agent clients name no
requester.

Environment: ``LINEAR_API_KEY``, and optionally ``LINEAR_URL`` (default
``https://api.linear.app``).
"""

from __future__ import annotations

import os
import sys

from coworkers_mcp_linear.auth import DEFAULT_API
from coworkers_mcp_linear.server import build_server


def main() -> None:
    key = os.environ.get("LINEAR_API_KEY")
    if not key:
        sys.exit("LINEAR_API_KEY must be set")
    url = os.environ.get("LINEAR_URL") or DEFAULT_API
    build_server(url, key, read_only=True, own_account=True).run("stdio", show_banner=False)


if __name__ == "__main__":
    main()
