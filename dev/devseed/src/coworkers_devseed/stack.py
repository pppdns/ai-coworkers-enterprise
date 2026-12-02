"""The seed's tools (R6b): their services in ``dev/compose.yaml``, which the development stack,
the ``coworkers-dev`` Compose project in ``docker-compose.yml``, includes (R9). Every command
here names the tools' services, so it never starts or removes the platform's.

Each tool is one connector's (by the registry's names, R4): its services, the volumes a
snapshot saves, and where the host reaches it. Paths are relative to the repo root, where
``scripts/seed`` runs. The logins and passwords are development constants, as in the Compose
file; nothing here is a secret.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

PROJECT = "coworkers-dev"
COMPOSE_FILE = Path("docker-compose.yml")
TOOLS_FILE = Path("dev/compose.yaml")  # the tools' own services, which docker-compose.yml includes

# The first admin in every tool (Gitea reserves `admin`), and every seeded person's password.
ADMIN_LOGIN = "sysadmin"
ADMIN_NAME = "Seed Admin"
ADMIN_PASSWORD = "Seed-Admin-2026!"  # noqa: S105 - a dev constant, as in dev/compose.yaml
USER_PASSWORD = "Seed-User-2026!"  # noqa: S105 - a dev constant


@dataclass(frozen=True)
class Links:
    """How the tool's URLs look for what the seed links to (R7), as ``str.format`` templates
    over ``base`` (its URL), ``org``, ``repo``, ``number``, ``book`` and ``page`` (slugs). A
    tool fills in the one for its own type."""

    ticket: str | None = None
    pr: str | None = None
    page: str | None = None


@dataclass(frozen=True)
class Tool:
    connector: str  # the registry's name for it
    kind: str  # its connector type, as the registry says; people's accounts there are per type
    app: str  # the service the seeder talks to
    services: tuple[str, ...]  # the app and its database
    volumes: tuple[str, ...]  # what a snapshot saves, without the project prefix
    url: str  # from the host
    links: Links = Links()
    admin_by_email: bool = False  # its admin signs in with an email, not ADMIN_LOGIN
    # Files beside the package's modules its structure (setup) or content stage runs, which its
    # snapshots' hashes cover besides its seeder's and writer's modules.
    setup_files: tuple[str, ...] = ()
    content_files: tuple[str, ...] = ()

    def describe(self) -> bytes:
        """Everything here a snapshot of it depends on, for its hash: this entry and the dev
        logins, so adding or changing another tool's entry doesn't change this one's."""
        fixed = (PROJECT, ADMIN_LOGIN, ADMIN_NAME, ADMIN_PASSWORD, USER_PASSWORD)
        return repr((self, fixed)).encode()


TOOLS: dict[str, Tool] = {
    t.connector: t
    for t in (
        # The registry's order (connectors.CONNECTORS).
        Tool(
            "redmine",
            "tickets",
            "redmine",
            ("redmine-db", "redmine"),
            ("redmine-db", "redmine-files"),
            "http://localhost:13080",
            Links(ticket="{base}/issues/{number}"),
            setup_files=("redmine_setup.rb",),
            content_files=("redmine_content.rb",),
        ),
        Tool(
            "gitea",
            "git",
            "gitea",
            ("gitea-db", "gitea"),
            ("gitea-db", "gitea-data"),
            "http://localhost:13000",
            Links(pr="{base}/{org}/{repo}/pulls/{number}"),
        ),
        Tool(
            "bookstack",
            "docs",
            "wiki",
            ("wiki-db", "wiki"),
            ("wiki-db", "wiki-data"),
            "http://localhost:16875",
            Links(page="{base}/books/{book}/page/{page}"),
            admin_by_email=True,
        ),
        Tool(
            "mattermost",
            "chat",
            "mattermost",
            ("mattermost-db", "mattermost"),
            ("mattermost-db", "mattermost-data", "mattermost-config"),
            "http://localhost:18065",
        ),
        # A second docs tool (R13), for the connector kit's evals: the platform's shared
        # stack leaves it off (scripts/eval --swap docs=wikijs).
        Tool(
            "wikijs",
            "docs",
            "wikijs",
            ("wikijs-db", "wikijs"),
            ("wikijs-db",),
            "http://localhost:13030",
            Links(page="{base}/{book}/{page}"),
            admin_by_email=True,
        ),
    )
}


class StackError(Exception):
    pass


def compose(*args: str, input: str | None = None) -> str:
    """Run ``docker compose`` on the seed project; its output, or ``StackError`` with it."""
    cmd = ["docker", "compose", "-p", PROJECT, "-f", str(COMPOSE_FILE), *args]
    done = subprocess.run(  # noqa: S603 - docker with our own arguments
        cmd, input=input, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        detail = (done.stderr or done.stdout or "").strip()
        raise StackError(f"`{' '.join(cmd[2:])}` failed: {detail[-2000:]}")
    return done.stdout


def services_config(services: Sequence[str]) -> str:
    """The services as Compose resolves them from the tools' own file, as canonical JSON: only
    their definitions, so neither the project's name nor the platform's settings in
    ``docker-compose.yml`` change it."""
    cmd = ["docker", "compose", "-p", PROJECT, "-f", str(TOOLS_FILE), "config", "--format", "json"]
    done = subprocess.run(  # noqa: S603 - docker with our own arguments
        [*cmd, *services], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise StackError(f"`{' '.join(cmd[2:])}` failed: {(done.stderr or done.stdout).strip()}")
    return json.dumps(json.loads(done.stdout)["services"], sort_keys=True)


def up(services: Sequence[str]) -> None:
    """Start the services and wait until they're healthy."""
    compose("up", "-d", "--wait", *services)


def exec_in(
    service: str,
    *cmd: str,
    user: str | None = None,
    env: dict[str, str] | None = None,
    input: str | None = None,
) -> str:
    """Run a command in a running service's container; its output."""
    opts = ["-T"] + (["-u", user] if user else [])
    for key, value in (env or {}).items():
        opts += ["-e", f"{key}={value}"]
    return compose("exec", *opts, service, *cmd, input=input)


def volume(name: str) -> str:
    """A volume's Docker name."""
    return f"{PROJECT}_{name}"


def has_volumes(tool: Tool) -> bool:
    """Whether the tool's volumes exist, so it has been started or restored before."""
    names = [volume(v) for v in tool.volumes]
    cmd = ["docker", "volume", "inspect", *names]
    done = subprocess.run(cmd, capture_output=True, check=False)  # noqa: S603 - ours
    return done.returncode == 0


def created(tool: Tool) -> str:
    """When the tool's first volume was made, or "" without one: it tells volumes made again
    apart from the ones a state marker was written for."""
    cmd = ["docker", "volume", "inspect", "-f", "{{.CreatedAt}}", volume(tool.volumes[0])]
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603 - ours
    return done.stdout.strip().replace(" ", "_") if done.returncode == 0 else ""


def remove(tool: Tool) -> None:
    """Remove the tool's containers and volumes, so it starts empty."""
    compose("rm", "--stop", "--force", *tool.services)
    names = [volume(v) for v in tool.volumes]
    cmd = ["docker", "volume", "rm", "--force", *names]
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603 - ours
    if done.returncode != 0:
        raise StackError(f"removing {tool.connector}'s volumes failed: {done.stderr.strip()}")


def pipe_in(service: str, data: bytes, *cmd: str, user: str | None = None) -> None:
    """Run a command in a running service's container with ``data`` on its standard input,
    such as a tar stream to unpack."""
    opts = ["-T"] + (["-u", user] if user else [])
    args = ["docker", "compose", "-p", PROJECT, "-f", str(COMPOSE_FILE), "exec", *opts, service]
    done = subprocess.run([*args, *cmd], input=data, capture_output=True, check=False)  # noqa: S603 - ours
    if done.returncode != 0:
        detail = (done.stderr or done.stdout or b"").decode(errors="replace").strip()
        raise StackError(f"`{' '.join(cmd)}` in {service} failed: {detail[-2000:]}")
