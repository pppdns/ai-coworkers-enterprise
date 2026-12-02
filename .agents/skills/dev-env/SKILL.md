---
name: dev-env
description: How a coding agent works with the local development environment (the development seed's Mattermost, Gitea, BookStack and Redmine, and the platform's stack) while building the platform. Use to start, reset or inspect these systems, call their APIs, act as a seeded employee, get dev tokens, or use the coding-agent MCP servers.
---

# Development environment

One shared Compose stack, `coworkers-dev`, holds the development seed's four tools, with the fictional company Meterwise ([dev/seed/](../../../dev/seed/README.md), [BIBLE.md](../../../dev/seed/BIBLE.md)), and the platform working against them. URLs and logins are in [README.md](../../../README.md); the coding-agent MCP servers are described in [.agents/AGENTS.md](../../../.agents/AGENTS.md).

## Start, tokens, reset

```sh
scripts/up               # the seed's tools, filled from snapshots or seeded, then the platform
.agents/mcp/tokens.sh    # writes .agents/mcp/.env; rerun after a seed restore or a stack reset
```

- **The seed's tools:** `scripts/seed up` starts them or restores them from local snapshots (`scripts/up` runs it first), `scripts/seed verify` checks them against the files, `scripts/seed restore <tool>` puts a tool back, `scripts/seed down` removes them. Details: [dev/devseed](../../../dev/devseed/AGENTS.md#verify). A restore drops the platform's shared account and bots there: `scripts/up` makes them again (it reruns the bootstrap and, when that stored new credentials, restarts the api and worker with them), then rerun `tokens.sh`.
- **The platform:** `platform-api` (http://localhost:8090/healthz), `platform-worker` and Arize Phoenix (http://localhost:6006), set up on every start by `platform-init` and `platform-bootstrap`. They're the deployment file, `deploy/compose.yaml`, with the dev settings in `dev/platform.env` and the dev secrets and seed admin in `dev/compose.env` (R12). Its checks: [packages/platform/AGENTS.md](../../../packages/platform/AGENTS.md#verify). When to reset the stack (`docker compose -p coworkers-dev down -v`, then `scripts/up`): [AGENTS.md](../../../AGENTS.md#coding-agent-workflow). Postgres has no host port; the dev-only `db-port` service (profile `dev`) forwards `127.0.0.1:55432` to it for DB-backed tests: `docker compose -p coworkers-dev up -d --no-deps db-port`. `--no-deps` keeps `postgres` from being recreated.

`.agents/mcp/tokens.sh` needs the platform's services up too: it mints a read-only database role and a Phoenix viewer key for the `postgres` and `phoenix` MCP servers. The `seed-<tool>` servers (`.agents/mcp/run.sh seed-<tool>`) need no tokens: they sign in with the seed's admin at launch.

## Calling the APIs

Load tokens with `set -a; . .agents/mcp/.env; set +a`. Quote URLs that contain `?` (zsh globbing), and pass `-g` to curl when a URL has `[]`, as Redmine's filters do (`f[]=status_id`): curl reads them as a glob otherwise. Never print token values. A 401 with a dev token means it's stale, for example after a seed restore: rerun `.agents/mcp/tokens.sh` (it replaces other worktrees' tokens too), or for a one-off read, sign in as the admin, `sysadmin` / `Seed-Admin-2026!` (BookStack: `sysadmin@meterwise.example`).

| System | Base URL | Auth header | Act as another user |
|---|---|---|---|
| Gitea | `http://localhost:13000/api/v1` | `Authorization: token $GITEA_ACCESS_TOKEN`, or basic auth as the admin | `Sudo: <login>` (admin auth; the dev token is read-only) |
| Redmine | `http://localhost:13080` (`.json` suffix) | `X-Redmine-API-Key: $REDMINE_API_KEY`, or basic auth | `X-Redmine-Switch-User: <login>` |
| Mattermost | `http://localhost:18065/api/v4` | `Authorization: Bearer $MATTERMOST_TOKEN`, or `POST /users/login` and the `Token` response header | none: log in as the user |
| BookStack | `http://localhost:16875/api` | `Authorization: Token $BOOKSTACK_TOKEN_ID:$BOOKSTACK_TOKEN_SECRET` (the admin's fixed dev token) | none: needs that user's own API token |
| Wiki.js (R13; the platform's connector is off) | `http://localhost:13030/graphql` | `Authorization: Bearer <jwt>` from `authentication.login` as `sysadmin@meterwise.example` (5 sign-ins a minute per address; send a random `X-Forwarded-For`) | none: sign in as the user; open a page's path with their `jwt` cookie |

All dev tokens belong to the admin, so they see everything, including restricted content.

**The platform's web console** (R16) is at `http://localhost:8090/console`, for platform admins only (`sysadmin` in dev): it sends the browser to Mattermost's sign-in and back. From a script, sign in to Mattermost, then follow the console's `/console/sign-in` redirects with Mattermost's `MMAUTHTOKEN` cookie set by hand (httpx and curl keep no cookie for `localhost`): [tests/e2e/test_console.py](../../../packages/platform/tests/e2e/test_console.py) does it.

Mattermost's container ships no shell, so `docker exec … sh` and `ls` fail there. Inspect its state and config through the API instead.

## Seed at a glance

- **People:** 50 current people in 9 teams, plus two who left, whose accounts are locked ([people.yaml](../../../dev/seed/people.yaml), [teams.yaml](../../../dev/seed/teams.yaml)). Every current person signs in with their login and `Seed-User-2026!` (BookStack: `<login>@meterwise.example`). `julia.becker` has no git account (`no_access: [git]`).
- **Places** ([places.yaml](../../../dev/seed/places.yaml)): Mattermost team and Gitea org `meterwise`; a `team-<key>` channel per team, question channels (`help-it`, `ask-people`, `ask-finance`, `ask-legal`, `deal-desk`, `support-escalations`), restricted channels (`leadership`, `security`, `hr-cases`, `payroll`, `legal-matters`, `finance-close`); ten repos (`infra` and `it-tools` restricted); Redmine projects `it`, `ingest`, `billing`, `support`, `product`, `finance`, `legal`, and restricted `people` and `security`; wiki books, three of them restricted.
- **Storylines:** 15, each with the facts evals check and its restricted parts and canaries ([BIBLE.md](../../../dev/seed/BIBLE.md#storylines), [storylines/](../../../dev/seed/storylines/)).
- **Bots,** one per agent, made by the platform's bootstrap: `help-bot` (company-wide; DM it, or in `#help-it`), `triage-bot` (in `#team-eng-billing`, `#eng` and `#support-escalations`), `deal-bot` (in `#team-sales` and `#deal-desk`), `support-bot` (in `#team-support` and `#support-escalations`), `platform-e2e` (the end-to-end tests'), and `coworkers`, the system-admin reader the Mattermost MCP server reads with. The stack's own platform answers only for its config's bots, so tests use `platform-e2e`.
- **The shared account** (S12), made by the bootstrap: `coworkers` in Redmine and Gitea (admins) and `coworkers@meterwise.example` in BookStack (Admin role). The seed lets BookStack's Editor role, every person's, comment.
- **Teams for policy** come from Redmine's groups in the stack (`COWORKERS_DIRECTORY=redmine`, [D33](../../../docs/ASSUMPTIONS.md#decided)); the seed's team file, `dev/team-file.yaml`, generated by `scripts/seed teams`, isn't used by the stack (`COWORKERS_TEAM_FILE` names a team file; R12).
- **Accounts per tool** ([D38](../../../docs/ASSUMPTIONS.md#decided)): everyone's login is the same in every tool except `diego.alvarez` (Billing): `dalvarez` in Gitea, `diego` (another email) in Redmine, which the stack's `COWORKERS_REDMINE__ACCOUNTS` maps. Act as him in a tool with that tool's login (`Sudo: dalvarez`, `X-Redmine-Switch-User: diego`). `docker compose -p coworkers-dev run --rm --no-deps platform-worker whois <login>` shows anyone's accounts and teams.
- **Handy test users:** `tobias.brandt` (Ingest; a member of the tests' `platform-tests` places), `julia.becker` (Sales: no git account; she reads the Sales Playbook but no other restricted place), `diego.alvarez` (other logins in Gitea and Redmine), `greta.holm` (People: `hr-cases`, Redmine `people`, People Ops Confidential), `olivia.marsh` (Billing's lead), `priya.raman` (leadership).
- **Throwaway places** for tests: Redmine project and Gitea repo `platform-tests`, BookStack book "Platform tests", channels `mcp-*` and `e2e-*`. `scripts/seed verify` ignores them; a write to a seeded place shows up there as drift (it doesn't look at new repos or channels).
- **Restricted content** carries synthetic canaries ([H6](../../../docs/ASSUMPTIONS.md#high-confidence)) that evals check. Don't copy it into docs, fixtures or commits.

## Rules

- The MCP servers for Gitea, Redmine and BookStack are read-only. Mattermost has no read-only mode: ask before posting.
- Prefer writes as a test user in a throwaway place; `scripts/seed verify` shows anything else you left, and `scripts/seed restore <tool>` undoes it.
- Admin dev tokens are for inspection. To check what a person can see, act as that person, not as admin ([D4](../../../docs/ASSUMPTIONS.md#decided)).
