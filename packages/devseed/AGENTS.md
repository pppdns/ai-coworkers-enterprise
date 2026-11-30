# packages/devseed

The development seed's format and its offline check ([R5](../../docs/MILESTONES.md#r5-seed-design-the-company-and-the-format), [D34](../../docs/ASSUMPTIONS.md#decided)). The seed's files are in [dev/seed/](../../dev/seed/README.md), which documents the format; R6 adds the seeders here.

## Modules

| Module | Holds |
|---|---|
| `model.py` | Pydantic models for every seed file (strict: unknown fields are errors), the offset dates (`"-21d 14:05"`, UTC) and audiences. |
| `check.py` | `check(dir) -> Report`: parses every file, then the rules across files. Each `Problem` names its file and the path inside it. |
| `__main__.py` | `python -m coworkers_devseed check [dir]`, wrapped by `scripts/seed`. |

## Rules

- **Development only.** The platform and the MCP servers never import this package (the import-linter contract "The product never imports the dev seed"), and the app image doesn't install it. Nothing it knows about the company may move into product code.
- **Offline and fast.** The check reads only the seed folder: no network, no tools, well under a second, so it runs on every edit and in `scripts/check`.
- **A new rule gets a case** in `tests/test_seed_check.py`'s table: a small edit to a copy of the seed and the message it must produce.

## Verify

- **Fast loop:** `scripts/seed check` (the real seed; prints the counts or one line per problem), and `scripts/check devseed` (lint, types, import contracts, the tests in an environment with only this package, the seed check, docs).
- **What a pass looks like:** `seed ok: 50 people, 9 teams, …`; `all checks passed`.
- **The test:** `uv run --no-sync pytest packages/devseed`: the real seed has no problems, and each broken copy fails with its message. Break a rule in `check.py` on purpose to see its case fail.
- **No live check yet:** R6 adds seeding the tools, and with it the second Compose project and the snapshot checks.
