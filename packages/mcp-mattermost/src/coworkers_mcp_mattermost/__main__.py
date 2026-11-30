"""``coworkers-mcp-mattermost``: the server over stdio for coding agents (.agents/mcp/run.sh). It needs
a requester for every call (``MATTERMOST_AS``), because Mattermost has no account that sees
everything as itself.

Environment: ``MATTERMOST_URL`` (default http://localhost:8065), ``MATTERMOST_TOKEN`` (a system
admin's) and ``MATTERMOST_AS`` (the login to read as).
"""

from __future__ import annotations

import os
import sys

from coworkers_mcp_mattermost.server import build_server


def main() -> None:
    token, login = os.environ.get("MATTERMOST_TOKEN"), os.environ.get("MATTERMOST_AS")
    if not token or not login:
        sys.exit("MATTERMOST_TOKEN and MATTERMOST_AS must be set")
    url = os.environ.get("MATTERMOST_URL", "http://localhost:8065")
    build_server(url, token, default_requester=login).run("stdio", show_banner=False)


if __name__ == "__main__":
    main()
