"""Remote MCP server files, schema v1 (M45): a config can't reach the stack's own services,
shadow a platform server or slip in a credential, and every file in the repo loads."""

from pathlib import Path

import pytest
import yaml

from coworkers_platform.management import SpecError, load_remote_server, load_remote_servers

REPO_CONFIG = Path(__file__).parents[4] / "agents"
GOOD = {
    "version": 1,
    "description": "d",
    "url": "https://mcp.example.com/mcp",
    "tools": {"search": "read", "send": None},
}


def _write(root: Path, body: object, name: str = "docs", team: str = "t") -> None:
    path = root / "teams" / team / "mcp" / f"{name}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(body))


def test_a_server_loads_with_its_defaults(tmp_path: Path) -> None:
    _write(tmp_path, GOOD)
    server = load_remote_servers(tmp_path, "t", ["docs", "redmine"])["docs"]
    assert (server.auth, server.audience) == ("none", "restricted")
    assert (server.risk("search"), server.risk("send")) == ("read", "external")


@pytest.mark.parametrize(
    ("body", "name"),
    [
        (GOOD | {"url": "http://mcp.example.com/mcp"}, "docs"),
        (GOOD | {"url": "https://redmine:3000/mcp"}, "docs"),  # a stack service
        (GOOD | {"url": "https://localhost/mcp"}, "docs"),
        (GOOD | {"url": "https://10.0.0.5/mcp"}, "docs"),
        (GOOD | {"url": "https://[::1]/mcp"}, "docs"),
        (GOOD | {"url": "https://127.1/mcp"}, "docs"),  # shorthand the resolver accepts
        (GOOD | {"url": "https://0x7f.1/mcp"}, "docs"),
        (GOOD | {"url": "https://localhost./mcp"}, "docs"),
        (GOOD | {"url": "https://mcp.example.com/mcp?api_key=x"}, "docs"),  # a key in git
        (GOOD | {"url": "https://u:p@mcp.example.com/mcp"}, "docs"),
        (GOOD | {"auth": {"bearer": "x"}}, "docs"),  # not in v1
        (GOOD | {"tools": {}}, "docs"),
        (GOOD | {"tools": {"Search": "read"}}, "docs"),
        (GOOD | {"tools": {"search": "dangerous"}}, "docs"),
        (GOOD | {"audience": "everyone"}, "docs"),
        (GOOD | {"headers": {"x": "y"}}, "docs"),  # unknown field
        (GOOD, "Docs"),
        ("not a mapping", "docs"),
    ],
)
def test_a_bad_server_is_refused(tmp_path: Path, body: object, name: str) -> None:
    _write(tmp_path, body, name)
    with pytest.raises(SpecError):
        load_remote_servers(tmp_path, "t", [name])


def test_a_platform_name_or_a_missing_file_is_refused(tmp_path: Path) -> None:
    _write(tmp_path, GOOD, "gitea")
    with pytest.raises(SpecError):
        load_remote_server(tmp_path, Path("teams/t/mcp/gitea.yaml"))
    with pytest.raises(SpecError, match="missing"):
        load_remote_servers(tmp_path, "t", ["nowhere"])


@pytest.mark.parametrize(
    "path",
    sorted(
        str(p.relative_to(REPO_CONFIG))
        for pattern in ("teams/*/mcp/*.yaml", "examples/mcp/*.yaml")
        for p in REPO_CONFIG.glob(pattern)
    ),
)
def test_the_repo_s_servers_and_examples_load(path: str) -> None:
    load_remote_server(REPO_CONFIG, Path(path))
