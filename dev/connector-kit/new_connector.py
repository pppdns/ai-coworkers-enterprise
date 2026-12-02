"""``scripts/new-connector <name> <type> [title]``: a new connector's skeleton from the kit's
templates (R13, docs/connectors/adding.md).

Every file under ``template/`` is copied to the same path in the repo, with ``{{name}}``,
``{{Title}}``, ``{{Class}}``, ``{{NAME}}`` and ``{{type}}`` filled in, in paths and text, and the
``.tmpl`` suffix dropped. It never overwrites a file and never edits a shared one: the lists
that name every connector are the developer's to change, and it prints them.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

TEMPLATE = Path(__file__).parent / "template"
ROOT = Path(__file__).parents[2]
TYPES = ("chat", "git", "tickets", "docs")
NAME = re.compile(r"^[a-z][a-z0-9]{1,30}$")  # a module, package and env name all at once
TITLE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .-]{0,40}$")  # goes into strings in the code

CHECKLIST = """\
Made the skeleton of the {type} connector {name}. Every KIT: comment is yours to fill in.
Then, by docs/connectors/adding.md (each step's section there):
  1. the registry: connectors/__init__.py (import, CONNECTORS)
  2. the workspace: packages/platform/pyproject.toml (dependency, uv source), uv lock,
     the Dockerfile's COPY line, and the root pyproject.toml (pytest marker {name},
     import-linter root_packages and the M40, D34 and R10 contracts)
  3. the MCP server's tools and tests; scripts/check mcp-{name}
  4. dev/devseed: stack.TOOLS, SEEDERS, WRITERS, and dev/compose.yaml's services
  5. scripts/test-layer: layer_mcp_{name} and its usage lines
  6. agents: a {name} tool block in each built-in agent with a {type} block, grants in the
     team policies, and eval undo hooks (evals/hooks.py) for the tools that write
  7. settings: dev/platform.env, dev/compose.env, deploy/ env examples and compose.yaml,
     dev/deploy-check/
  8. docs: docs/connectors/{name}.md, its row in docs/connectors/README.md, and the docs that
     list connectors (D30, README.md, AGENTS.md)
"""


def names(name: str, kind: str, title: str) -> dict[str, str]:
    return {
        "{{name}}": name,
        "{{Title}}": title,
        "{{Class}}": name.capitalize(),
        "{{NAME}}": name.upper(),
        "{{type}}": kind,
    }


def fill(text: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        text = text.replace(key, value)
    return text


def render(name: str, kind: str, title: str, dest: Path) -> list[Path]:
    """Write the skeleton under ``dest``; the files made. ``ValueError`` before writing
    anything, for a bad name or type, or a file that exists already."""
    if not NAME.match(name):
        raise ValueError(f"{name!r}: a connector's name is lowercase letters and digits")
    if not TITLE.match(title):
        raise ValueError(f"{title!r}: a title is letters, digits, spaces, dots and dashes")
    if kind not in TYPES:
        raise ValueError(f"{kind!r}: the type is one of {', '.join(TYPES)}")
    values = names(name, kind, title)
    plan = {
        dest / fill(str(src.relative_to(TEMPLATE)).removesuffix(".tmpl"), values): src
        for src in sorted(TEMPLATE.rglob("*.tmpl"))
    }
    if taken := [str(p.relative_to(dest)) for p in plan if p.exists()]:
        raise ValueError(f"these exist already: {', '.join(taken)}")
    for path, src in plan.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(fill(src.read_text(), values))
    return list(plan)


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print("usage: scripts/new-connector <name> <type> [title]", file=sys.stderr)  # noqa: T201
        return 2
    name, kind = argv[0], argv[1]
    title = argv[2] if len(argv) == 3 else name.capitalize()
    try:
        made = render(name, kind, title, ROOT)
    except ValueError as e:
        print(f"FAIL  {e}", file=sys.stderr)  # noqa: T201
        return 1
    for path in made:
        print(f"made  {path.relative_to(ROOT)}")  # noqa: T201
    print(CHECKLIST.format(name=name, type=kind))  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
