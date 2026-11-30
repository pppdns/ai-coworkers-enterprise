---
name: verify
description: Which of this repo's checks to run for a change, how to run them, and how to read the result. Use before calling a task done, after changing platform code, docs, Compose or migrations, and when a check fails and you need the right command.
---

# Verify a change

The tiers and their rules are in [AGENTS.md](../../../AGENTS.md#verification-loops); each part's commands and live checks are in its own `AGENTS.md` (core package: [packages/platform/AGENTS.md](../../../packages/platform/AGENTS.md#verify)). This skill picks the commands.

## 1. Module checks, after every change (seconds)

```sh
scripts/check <module> [...]   # core modules you touched: cli api bootstrap connectors db settings ...
scripts/check                  # everything; also for docs-only, config or cross-module changes
```

- Each step prints `ok` or `FAIL`; a failure shows its output, then `failed: <steps>`. Exit 1 means at least one failed.
- `ruff format` failed: run `uv run ruff format <files>`. `ruff check`: `uv run ruff check --fix <files>`, then fix the rest by hand.
- `import layers` failed: an import goes up a layer, or a new module isn't listed in `[tool.importlinter]` in `pyproject.toml`. Fix the import; don't move the module to make it pass.
- `docs` failed: a broken link, `#anchor` or Mermaid block in the named file.

## 2. Layer and live checks, when the change reaches the stack

Check the load first (`uptime`) and run these one at a time.

| Changed | Run |
|---|---|
| A migration or the runner (`db`) | `docker compose -p coworkers-dev build platform-api`, then `scripts/test-layer db`: it runs the built image, not your working tree. Then `scripts/test-layer runs` for the tables |
| Events, jobs, audit, runs, the gateways, agents (anything with a `db` test) | `scripts/test-layer runs` (host pytest on throwaway databases through the dev-only `db-port`, `127.0.0.1:55432`); pass `-k <name>` to narrow it. These tests are skipped by `scripts/check`, so it alone isn't enough |
| A connector (`connectors/`), its settings, or which connector types an agent needs | `scripts/check connectors management runs`, then `scripts/test-layer runs -k setup` (each connector's setup against a stub). With the stack up, the "Agents and connectors" live check in [packages/platform/AGENTS.md](../../../packages/platform/AGENTS.md#verify): `coworkers-platform agents` with a connector turned off |
| Compose, the Dockerfile, `platform-init/`, the bootstrap, settings | `docker compose -p coworkers-dev up -d --wait --build platform-init phoenix platform-bootstrap platform-api platform-worker`, twice: the second run recreates nothing but the one-shots. Then the live checks in [packages/platform/AGENTS.md](../../../packages/platform/AGENTS.md#verify) |
| Logging, tracing or redaction (`telemetry`) | `scripts/check telemetry`, then the "Redaction reaches Phoenix" live check |
| An MCP server | `scripts/test-layer mcp-<system>` (`mcp-redmine`, `mcp-gitea`, `mcp-bookstack`, `mcp-mattermost`): contract tests as test users against the seeded system |
| The development seed (`dev/seed/`) or its checker (`packages/devseed`) | `scripts/seed check` after every edit (under a second; one line per problem), then `scripts/check devseed`. A new rule gets a case in `packages/devseed/tests/test_seed_check.py` |
| The scenario seed (`scenario-seed/`, the bootstrap's `scenarios` part) | `scripts/check bootstrap` (the files load), then run the part twice on a throwaway database: the second run records every object and creates none |
| A platform agent's spec, instructions or policy, or anything a run's answer depends on | `scripts/check policy`, then `scripts/eval <agent> --case <name>` (paid, cents), then the agent's whole suite. A failing case's report shows its tools and reply; read the run's trace in Phoenix for more |
| Chat, the api's intake or callbacks, how runs reply (audience, progress, reactions) | `scripts/test-layer mattermost`: end to end with a scripted model; about 15 s |
| The model gateway or the route settings | `scripts/test-layer model` (paid, cents: the real model through each route) |
| Before merging | `scripts/verify`, all of the above but the evals one at a time; `--live` adds `model`. Spec or prompt changes also need `scripts/eval` (paid, under a dollar) |

- Name the services in `up`: an unnamed `up` from a worktree can restart shared services ([LEARNINGS](../../LEARNINGS.md#up-from-another-checkout-recreates-postgres-and-wiki-db)).
- Reset the shared stack only when the check needs it, such as a from-scratch start ([AGENTS.md](../../../AGENTS.md#coding-agent-workflow)).

## 3. Report

One line per check you ran, with its result. A check you couldn't run is outstanding, never passed. Name the live effect you saw (a healthy service, a masked span, a denied query).
