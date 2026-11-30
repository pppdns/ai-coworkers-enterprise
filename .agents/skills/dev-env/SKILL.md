---
name: dev-env
description: How a coding agent works with the local development environment (Mattermost, Gitea, BookStack, Redmine) while building the platform. Use to start, reset or inspect these systems, call their APIs, act as a seeded employee, get dev tokens, or use the coding-agent MCP servers.
---

# Development environment

Four seeded systems run in Docker Compose. URLs and logins are in [README.md](../../../README.md); the coding-agent MCP servers are described in [.agents/AGENTS.md](../../../.agents/AGENTS.md).

## Start, tokens, reset

```sh
docker compose -p coworkers-dev up -d --wait   # first run restores seed/
.agents/mcp/tokens.sh                          # writes .agents/mcp/.env; rerun after every reset
docker compose -p coworkers-dev down -v        # reset: wipes all changes and the dev tokens
```

When to reset: ([AGENTS.md](../../../AGENTS.md#coding-agent-workflow)). `.agents/mcp/tokens.sh` also turns on personal access tokens in Mattermost (off in the seed). It also needs the platform's services up: it mints a read-only database role and a Phoenix viewer key for the `postgres` and `phoenix` MCP servers.

The same stack runs the platform: `platform-api` (http://localhost:8090/healthz), `platform-worker` and Arize Phoenix (http://localhost:6006), set up on every start by `platform-init` and `platform-bootstrap`. Its checks: [packages/platform/AGENTS.md](../../../packages/platform/AGENTS.md#verify). From a worktree, name the services you start ([LEARNINGS](../../LEARNINGS.md#up-from-another-checkout-recreates-postgres-and-wiki-db)). Postgres has no host port; the dev-only `db-port` service (profile `dev`) forwards `127.0.0.1:55432` to it for DB-backed tests: `docker compose -p coworkers-dev up -d --no-deps db-port`. `--no-deps` keeps `postgres` from being recreated.

### The development seed's own tools

R6 adds a second Compose project, `coworkers-seed`, with Meterwise's tools: its people, teams, channels, repos, projects and books, and their content as R7 writes it (chat first). Read it through the platform's own servers with `.agents/mcp/run.sh seed-<tool>`. Every person signs in with their login (BookStack: `<login>@meterwise.example`) and `Seed-User-2026!`. `scripts/seed up` starts it or restores it from snapshots, `scripts/seed verify` checks it against the files, `scripts/seed down` removes it; details in [packages/devseed](../../../packages/devseed/AGENTS.md#verify). It never touches `coworkers-dev`, and its tokens aren't in `.agents/mcp/.env`.

| System | URL | Admin | API auth |
|---|---|---|---|
| Mattermost | http://localhost:18065 | `sysadmin` / `Seed-Admin-2026!` | `POST /api/v4/users/login`, then `Authorization: Bearer <its Token response header>` |
| Gitea | http://localhost:13000 | `sysadmin` / `Seed-Admin-2026!` | basic auth |
| Redmine | http://localhost:13080 | `sysadmin` / `Seed-Admin-2026!` | basic auth (`.json` suffix) |
| BookStack | http://localhost:16875 | `sysadmin@meterwise.example` / `Seed-Admin-2026!` | `Authorization: Token <id>:<secret>`, the dev token in `admins.py` |

## Calling the APIs

Load tokens with `set -a; . .agents/mcp/.env; set +a`. Quote URLs that contain `?` (zsh globbing), and pass `-g` to curl when a URL has `[]`, as Redmine's filters do (`f[]=status_id`): curl reads them as a glob otherwise. Never print token values. A 401 with a dev token means it's stale, for example after a reset elsewhere: rerun `.agents/mcp/tokens.sh` (it replaces other worktrees' tokens too), or for a one-off read, sign in with the admin login from README.

| System | Base URL | Auth header | Act as another user |
|---|---|---|---|
| Gitea | `http://localhost:3000/api/v1` | `Authorization: token $GITEA_ACCESS_TOKEN` | `Sudo: <login>` (admin token; the dev token is read-only) |
| Redmine | `http://localhost:3080` (`.json` suffix) | `X-Redmine-API-Key: $REDMINE_API_KEY` | `X-Redmine-Switch-User: <login>` |
| Mattermost | `http://localhost:8065/api/v4` | `Authorization: Bearer $MATTERMOST_TOKEN` | none: log in as the user (`POST /users/login`) |
| BookStack | `http://localhost:6875/api` | `Authorization: Token $BOOKSTACK_TOKEN_ID:$BOOKSTACK_TOKEN_SECRET` | none: needs that user's own API token |

All dev tokens belong to the admin accounts, so they see everything, including restricted content.

Mattermost's container ships no shell, so `docker exec … sh` and `ls` fail there. Inspect its state and config through the API instead.

## Seed at a glance

- About 3,000 employees, same login everywhere: `first.last` / `Foo-User-2026!` (BookStack uses `first.last@foo.example`).
- Mattermost teams `foo` (Foo Corp) and `labs` (Foo Labs); Gitea org `foo` with about 40 service repos; BookStack shelf "Foo Corp Handbook" with books per department.
- Redmine projects: `eng`, `people` and `security` are private; `data`, `finance`, `it`, `legal`, `support` are public. `platform-tests` (private) is the platform's own, for contract tests; `foo-agents` is the platform's shared Redmine account, a Redmine admin (both from MS2).
- Mattermost bots, one per agent (MS3): `gateway-triage` (the API Gateway team's agent, in `Team Eng Api Gateway`), `helpdesk` (company-wide, M44) and `deal-desk` (in the scenario channels, MS4), `platform-e2e` (the end-to-end tests'), and `foo-agents`, the system-admin reader the Mattermost MCP server reads with. Mention one in a channel it's in, or DM it, to start a run. The stack's own platform answers only for its config's bots, so tests use `platform-e2e`.
- Teams are in `agents/company/teams.yaml` ([H4](../../../docs/ASSUMPTIONS.md#high-confidence)). Handy test users: `lena.rossi` (`eng-api-gateway`, sees Redmine `eng`), `ada.tanaka` (Sales: sees none of the restricted sources and has no Gitea account), `harper.petrov` (`eng-api-gateway` and its Gitea team, can request reviews), `ines.weber` (People Ops: the BookStack role, `hr-cases`, Redmine `people`).
- Shared agent accounts (S12), made by the bootstrap: `foo-agents` in Redmine, Gitea (admins) and BookStack (Admin role), with their credentials in the platform's secrets store. The bootstrap also lets BookStack's Editor role, every employee's, comment; the seed lets only Admin.
- Restricted content (Payroll, HR Cases, Exec, Legal, Security Private, People Ops – Confidential) is a deliberate permission test ([H6](../../../docs/ASSUMPTIONS.md#high-confidence)). Don't copy it into docs, fixtures or commits.
- **The provided seed is presentational** ([D19](../../../docs/ASSUMPTIONS.md#decided)): many threads point at data that's missing or says otherwise ([what the seed must exercise](../../../docs/USE_CASES.md#what-the-seed-must-exercise)). Explore and demo with it, but never build an eval on its thread replies or links. Evals use the scenario seed ([scenario-seed/](../../../scenario-seed/README.md)), which the bootstrap writes on top and records in the `scenario_objects` ledger; find a scenario's objects there (`SELECT * FROM scenario_objects` in `coworkers_platform`).

## Rules

- The MCP servers for Gitea, Redmine and BookStack are read-only. Mattermost has no read-only mode: ask before posting.
- Prefer writes as a test user in a throwaway place, and reset afterwards. Never write to the seed files in `seed/`.
- Admin dev tokens are for inspection. To check what a person can see, act as that person, not as admin ([D4](../../../docs/ASSUMPTIONS.md#decided)).
