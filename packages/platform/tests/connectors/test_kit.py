"""The connector kit (R13) stays usable: its skeleton, rendered for a made-up connector, passes
lint, format and type checks, its MCP server's stubbed tests pass, and its connector, seeder and
writer modules have what the registry and the seed engine call. A change to the shared shapes
that the templates miss fails here, not when the next connector is added."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from coworkers_devseed.seeders import gitea as a_seeder
from coworkers_devseed.writers import gitea as a_writer

ROOT = Path(__file__).parents[4]
NAME = "kitdemo"


def _load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# The kit's renderer, a script rather than a package.
new_connector = _load(ROOT / "dev" / "connector-kit" / "new_connector.py", "new_connector")


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> Path:
    dest = tmp_path_factory.mktemp("kit")
    new_connector.render(NAME, "docs", "Kit Demo", dest)
    return dest


def _run(*args: str, cwd: Path) -> None:
    done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False)  # noqa: S603
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]


def _public(module: ModuleType) -> set[str]:
    return {n for n, v in vars(module).items() if callable(v) and v.__module__ == module.__name__}


def test_the_skeleton_passes_lint_format_and_types(made: Path) -> None:
    config = str(ROOT / "pyproject.toml")
    _run(sys.executable, "-m", "ruff", "check", "--config", config, ".", cwd=made)
    _run(sys.executable, "-m", "ruff", "format", "--check", "--config", config, ".", cwd=made)
    src = f"packages/mcp-{NAME}/src"
    _run(sys.executable, "-m", "ty", "check", "--extra-search-path", src, ".", cwd=made)


def test_the_skeletons_server_tests_pass(made: Path) -> None:
    tests = made / f"packages/mcp-{NAME}/tests/test_{NAME}_server.py"
    env_path = str(made / f"packages/mcp-{NAME}/src")
    done = subprocess.run(  # noqa: S603 - pytest on the rendered tests
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o",
         "asyncio_mode=auto", str(tests)],
        cwd=made, capture_output=True, text=True, check=False,
        env={"PYTHONPATH": env_path, "PATH": "/usr/bin:/bin"},
    )  # fmt: skip
    assert done.returncode == 0, done.stdout[-3000:]


def test_the_skeletons_modules_fit_the_registry_and_the_seed_engine(made: Path) -> None:
    sys.path.insert(0, str(made / f"packages/mcp-{NAME}/src"))
    try:
        connector = _load(
            made / f"packages/platform/src/coworkers_platform/connectors/{NAME}.py", "kit_c"
        ).CONNECTOR
        assert (connector.name, connector.type) == (NAME, "docs")
        assert set(connector.risks) == {"search"}
        assert connector.settings.model_config["env_prefix"] == f"COWORKERS_{NAME.upper()}__"
        seeder = _load(made / f"dev/devseed/src/coworkers_devseed/seeders/{NAME}.py", "kit_s")
        writer = _load(made / f"dev/devseed/src/coworkers_devseed/writers/{NAME}.py", "kit_w")
    finally:
        sys.path.remove(str(made / f"packages/mcp-{NAME}/src"))
    # What the seed engine calls on every seeder and writer, as an existing one has it.
    assert {"admin_ready", "ensure_admin", "seed", "probe"} <= _public(a_seeder)
    assert {"admin_ready", "ensure_admin", "seed", "probe"} <= _public(seeder)
    assert isinstance(seeder.SETUP_RERUNS, bool)
    assert {"build", "write", "verify"} <= _public(a_writer) & _public(writer)
