# Milestones

The roadmap of the open source project: what gets built, in which order, and how each step is checked. Milestone IDs are `R1`, `R2`… (not the `M` IDs in [ASSUMPTIONS.md](ASSUMPTIONS.md)). The direction behind it is [D29](ASSUMPTIONS.md#decided)–[D37](ASSUMPTIONS.md#decided). Features beyond the roadmap are in [FUTURE_WORK.md](FUTURE_WORK.md).

Re-planned with the user on 2026-11-30, when the project stopped being a prototype and became an open source project. The milestones before that (`MS0`–`MS4`) built the platform's core and are summarized at the end ([Built before the repurpose](#built-before-the-repurpose)); the rest of the old plan is replaced by this one.

## How to work through it

- **One milestone at a time, each in its own session.** A milestone is one branch, merged to `main` when its checks pass and the user says yes ([AGENTS.md](../AGENTS.md#coding-agent-workflow)). Large ones are split into lettered steps (`R7a`, `R7b`) that each merge on their own.
- **Start from this file.** Each milestone lists its goal, scope, what to decide first, its fast check and when it's done, plus the facts found while planning, with file paths. Settle the *decide first* items with the user before writing code.
- **Fast loop first.** Every milestone names a check that runs in seconds; build it before the change if it doesn't exist ([Verification loops](../AGENTS.md#verification-loops)).
- **Nothing is deleted before its replacement passes.** The first seed kept every check green until [R9](#r9-remove-the-old-seed) removed it.
- **New seed work never broke other sessions:** it ran in a second Compose project with empty volumes, beside the shared stack ([R6](#r6-seed-engine-from-empty-tools-to-the-companys-structure)), until R9 folded the two.
- **Decide when needed.** Later milestones stay short on purpose and get detail when they're next.
- **Done means verified and documented:** the checks pass, and the docs say what's true, including this file's status table.

## Overview

```mermaid
flowchart LR
    subgraph A["A. Clean slate"]
        R1["R1 Docs and roadmap"] --> R2["R2 Rename"] --> R3["R3 Remove self-service"]
    end
    subgraph B["B. Connector basics"]
        R4["R4 Connector registry"]
    end
    subgraph C["C. Own seed"]
        R5["R5 Seed design"] --> R6["R6 CI and seed engine"] --> R7["R7 Seed content"] --> R8["R8 Move to new seed"] --> R9["R9 Remove old seed"]
    end
    subgraph D["D. Truly pluggable"]
        R10["R10 Chat connector"] --> R11["R11 Identity and directory"] --> R12["R12 Dev and deploy split"] --> R13["R13 Connector kit"]
    end
    subgraph E["E. Product features"]
        R14["R14 More agent skills"] --> R15["R15 Scheduled work"] --> R16["R16 Web console"] --> R19["R19 Popular connectors"] --> R18["R18 First release"]
        R17["R17 Benchmarks"] --> R18
    end
    R3 --> R4 --> R5
    R9 --> R10
    R13 --> R14
    R13 --> R17
```

| ID | Milestone | Status |
|---|---|---|
| R1 | Direction, roadmap and doc cleanup | Done |
| R2 | Rename to a neutral working name | Done |
| R3 | Remove team self-service | Done |
| R4 | Connector registry and agent resolution | Done |
| R5 | Seed design: the company and the format | Done |
| R6 | CI, and the seed engine: from empty tools to the company's structure | Done |
| R7 | Seed content: engines per connector, then storylines | Done |
| R8 | Move agents, tests and evals to the new seed | Done |
| R9 | Remove the old seed | Done |
| R10 | Chat as a connector type | Done |
| R11 | Identity mapping and the directory | Done |
| R12 | Dev stack and deployment split | Done |
| R13 | Connector kit and the first new connector | Done (2026-12-02): the kit (R13a), and Wiki.js built from it (R13b) |
| R14 | More agent skills | Done (2026-12-02): thread summaries in `help-bot`; `support-bot`, with `link_issues` and bot channels |
| R15 | Scheduled work | Done: R15a, bots' own accounts; R15b, schedules and the standup bots; R15c, the bot as write author |
| R16 | Web console | Done (2026-12-03): R16a, sign-in and runs; R16b, agents, connectors and policy |
| R17 | Model benchmarks and a second provider | Not started |
| R18 | First public release | Not started |
| R19 | Popular connectors | In progress: R19a done (2026-12-03), GitHub and Linear offline; R19b, live, waits for test accounts |

## What planning found

Facts from the analysis on 2026-11-30 that several milestones rely on: a snapshot from before R2, so names and paths have moved since (each item says where). Paths are under `packages/platform/src/coworkers_platform/` (`foo_platform` before R2) unless they say otherwise.

- **The core is generic already:** runs, jobs, events, policy, audit, model gateway, telemetry, rundata and the check tiers name no system.
- **The four systems are wired in through a few lists:**
  - the MCP server list in `tool_gateway/servers.py`, repeated as `SERVERS` in `management/specs.py` since R3 (`PLATFORM_SERVERS` in `management/remote.py` before);
  - per-system fields (`<system>_url`, `<system>_public_url`, admin passwords) in `settings/__init__.py`, set by `FOO_*` variables in `docker-compose.yml`;
  - the fixed bootstrap sequence in `bootstrap/__init__.py`, with one module per system;
  - (R4 replaced these three with the connector registry, `connectors/`;)
  - the four `mcp-*` package names in the root `pyproject.toml` (workspace and import-linter contracts), `packages/platform/pyproject.toml` and the `Dockerfile`.
- **Acting as the requester is different in each MCP server,** all through one admin account per system ([S4](ASSUMPTIONS.md#simplifications), [S12](ASSUMPTIONS.md#simplifications)): Redmine switches user, Gitea uses `Sudo`, BookStack re-implements BookStack's permission rules, Mattermost checks membership and mints a short-lived token. A connector owns its strategy.
- **Mattermost is the deepest coupling.** `chat/interface.py`'s `ChatInterface` covers only what the worker posts. Intake (`chat/intake.py`, `api/mattermost.py`), the approval callback, bot provisioning (`bootstrap/mattermost.py`, `connectors/mattermost.py` since R4), `Event.source` (`events/model.py`), the spec's `bot` rule (`management/specs.py`) and the worker's wiring (`cli/worker.py`) are Mattermost-only. (R10 made these the chat interface's and the chat connector's: Mattermost's parts are in `connectors/mattermost/`, the intake in `api/intake.py`.)
- **Identity is implicit:** the Mattermost username is the login in every system (`api/mattermost.py`; since R10 `MattermostChat.requester` in `connectors/mattermost/adapter.py`); BookStack maps it to `<login>@foo.example`.
- **The first seed (`seed/`) underlies nearly everything:** the admin logins the bootstrap uses, 6,040 users, the 4,225-line `agents/company/teams.yaml`, `scenario-seed/` (which creates no users, channels, projects, books or repos of its own), all four MCP contract suites, the end-to-end tests, the evals, `scripts/test-layer`, `.agents/mcp/tokens.sh` and the `dev-env` skill. Without it the bootstrap can't log in. About 470 references to seed logins sit outside `teams.yaml`; `lena.rossi` and `ada.tanaka` are about 40% of them.
- **The most seed-coupled code** is `bootstrap/scenarios.py` (typed seed objects per system) and `evals/runner.py` (admin clients and undo per tool), about 1,000 lines.

## Phase A. Clean slate

### R1. Direction, roadmap and doc cleanup

- **Status:** done on 2026-11-30.
- **Goal:** the docs describe the open source project and its roadmap; nothing describes the prototype's original brief.
- **Scope:** this roadmap; the direction as decisions ([D29](ASSUMPTIONS.md#decided)–[D37](ASSUMPTIONS.md#decided)); prototype-only and team-self-service items removed from [ASSUMPTIONS.md](ASSUMPTIONS.md), [FUTURE_WORK.md](FUTURE_WORK.md), [ARCHITECTURE.md](ARCHITECTURE.md), [EVALUATIONS.md](EVALUATIONS.md) and [USE_CASES.md](USE_CASES.md); the original brief, the packaging zip script, the demo video and its pipeline, and the team file's generator (seed-specific) deleted; `LICENSE`; README and `AGENTS.md` rewritten.
- **Not here:** any code, names (R2), the seed (R5–R9).
- **Fast check:** `scripts/check-docs`.
- **Done when:** it passes, and no doc describes the original brief or its delivery.

### R2. Rename to a neutral working name

- **Status:** done on 2026-11-30. The working name is `coworkers`, chosen with the user: `coworkers_platform` (package, database, roles), `coworkers-platform` (distribution, CLI, image, Phoenix project), `coworkers_mcp_*`, `COWORKERS_`, Compose project `coworkers-dev`, skill `dev-env`, and `config-repo/` became `agents/`. The CLI isn't a bare `coworkers`, so a later rename can't hit prose. `scripts/rename-project --from coworkers --to <name>` does the final rename.
- **Goal:** the code and the stack carry a neutral name, and the final name is one rerun away ([D36](ASSUMPTIONS.md#decided)).
- **Scope:** a rerunnable rename script (in `scripts/`) for the package and import names (`foo_platform`, `foo_mcp_*`, `foo-platform` CLI, `foo-platform:dev` image), the `FOO_` env prefix, the `takehome` Compose project name (about 50 references in 18 files, including `.claude/settings.json`, `.agents/hooks/env-status.sh`, `.agents/mcp/tokens.sh`, `scripts/test-layer`), and the `foo-env` skill's name. Seed-bound names stay until R8: `foo.example`, Mattermost team `foo`, `foo-agents`, `foo-admin`, the `Foo-*-2026!` passwords.
- **Decide first:** the working name; whether `config-repo/` gets a clearer name in the same pass ([M41](ASSUMPTIONS.md#delivery)).
- **Fast check:** `scripts/check` (lint, types, imports, unit tests) after the script runs.
- **Done when:** `scripts/verify` passes after recreating the stack ([when to recreate](../AGENTS.md#coding-agent-workflow)); grep finds the old names only in seed-bound files; a second run of the script changes nothing.
- **Watch:** recreating the stack makes other checkouts' MCP tokens stale; they rerun `.agents/mcp/tokens.sh`.

### R3. Remove team self-service

- **Status:** done on 2026-11-30. Teams' remote MCP servers, the `research` agent and DeepWiki are gone; a spec naming a tool of no built-in server is refused at load (`management.SERVERS` then; the connector registry since R4).
- **Goal:** only the agents and tools in this repo exist; teams can't add servers by config ([D29](ASSUMPTIONS.md#decided)).
- **Scope:** delete the remote MCP servers (M45): `management/remote.py`, the remote path in `tool_gateway/gateway.py`, `agents/teams/eng-architecture/` (the DeepWiki config, the `research` agent and its suite), `agents/examples/mcp/`, their tests, the live check and their docs. Remove M45 and its mentions from the docs.
- **Decide first:** nothing open.
- **Fast check:** `scripts/check management tool_gateway policy`.
- **Done when:** `scripts/verify` passes; a spec naming a tool that no built-in server has is refused at load (a test).

## Phase B. Connector basics

### R4. Connector registry and agent resolution

- **Status:** done on 2026-11-30.
  - **Decided with the user:** spec v2 with a tool block per connector plus `needs` ([M2](ASSUMPTIONS.md#composition)); settings as `COWORKERS_<NAME>__<FIELD>`, each connector's own model; a connector on only with `__ENABLED=true` ([D30](ASSUMPTIONS.md#decided)).
  - **Built:** `connectors/` (one module per tool with its settings, credential name, MCP server and setup, moved from `bootstrap/` and `tool_gateway/servers.py`; `CONNECTORS`, `load`, `catalog`, `build_servers`, `ensure_all`), a new import layer below the top one. `management.Catalog`; `LoadedSpec.tools` and `.off`. An agent that's off gets no bot, its messages start no run, and the worker logs why. `coworkers-platform agents` lists them. `Settings` names no tool. The Mattermost team is now a setting (`COWORKERS_MATTERMOST__TEAM`), not a default; since the review of 2026-11-30 the Mattermost MCP server takes its default team from it too, and BookStack's email domain is a setting (`COWORKERS_BOOKSTACK__EMAIL_DOMAIN`; dropped in R11, when the platform started finding each person's BookStack email).
  - **Left for later:** per-connector instructions when a type gets a second connector (R13); the scenario seed needs all four connectors and skips itself otherwise (deleted in R9).
- **Goal:** a connector is one object in one list, and agents use whatever connectors are enabled ([D30](ASSUMPTIONS.md#decided), [D32](ASSUMPTIONS.md#decided)). No behaviour change with all four enabled.
- **Scope:**
  - A `Connector` per system: name, type (`chat`, `git`, `tickets`, `docs`), a settings model with `enabled`, its secret names, `build_server` and `ensure` (its bootstrap part). One plain list in code replaces `tool_gateway/servers.py`'s list, `management.SERVERS`, the flat settings fields and the fixed bootstrap sequence. No plugin discovery ([M3](ASSUMPTIONS.md#composition)).
  - Agent specs name the connector types they need and give a tool block per supported connector; they resolve against the enabled connectors at load, and an agent whose needed type has no enabled connector is off, with a log line saying why.
  - Policy and evals keep today's tool names ([D31](ASSUMPTIONS.md#decided)).
- **Decide first:** the spec schema change (v2), and where a connector's settings live in the env (`<PREFIX>_<CONNECTOR>__URL` or similar).
- **Fast check:** `scripts/check tool_gateway management settings bootstrap`.
- **Done when:** `scripts/verify` passes; a test with one connector disabled shows the platform starting without it and the agents that need its type turned off.

## Phase C. Own seed

The development seed replaces the first seed ([D34](ASSUMPTIONS.md#decided)). It's for development, tests, evals and demos only; nothing in the product names it.

### R5. Seed design: the company and the format

- **Status:** done on 2026-11-30.
  - **Decided with the user:** the company is **Meterwise** (`meterwise.example`), a usage-based billing API; Tallyfern was dropped as unnatural, and Pied Piper because it's HBO's brand and the repo is public. The seed lives in `dev/seed/`. The built-in agents get natural names, `help-bot`, `triage-bot`, `deal-bot`, `support-bot` and `standup-bot`, renamed in code in R8.
  - **Built:** [the bible](../dev/seed/BIBLE.md) (50 people in 8 teams plus leadership, a dissolved Data Platform team, customers and partners, the conventions per tool) with the people, teams and places in YAML; 15 storylines with the facts evals check and their restricted parts and canaries; the double charge written out across all four types as the worked example. The format is in [dev/seed/README.md](../dev/seed/README.md): times are UTC offsets from the seed day, `{ref:key}` and `{date:-21d}` placeholders, audiences as teams plus people, and content that never names the tools.
  - **The check:** `scripts/seed check`, in a dev-only workspace package ([dev/devseed](../dev/devseed/AGENTS.md)) that the product can't import (an import-linter contract); `scripts/check` runs it. It caught two real slips in the worked example while it was written.
  - **Left for later:** the content of the other 14 storylines and the background life (R7).
  - **Reviewed again on 2026-11-30:** the checker gained the rules the README promised (titles, assignees, working hours, canary bookkeeping, CODEOWNERS), a routing storyline (UC6) and canaries for `payroll` and `legal-matters` were added, and what the tools can't do directly went into R6's *Decide first*.
- **Goal:** an approved description of the fictional company and a seed format that an offline validator checks. No tool code.
- **Scope:**
  - **The company bible:** a B2B SaaS company with one product; 6–8 teams (engineering split into two or three teams, product, support, sales, IT, people ops, finance); about 50 people with roles, managers, time zones and a voice each; customers and partners; the systems' conventions (channel names, repo names, ticket projects, wiki books).
  - **10–15 storylines that cross tools,** each written for one or more of the built-in agents ([D29](ASSUMPTIONS.md#decided)): an incident with its postmortem, a stale PR review, a request stuck between teams, a pricing exception, an outdated runbook, a confidential HR matter, a support escalation that duplicates a known bug, an unowned service. Each lists the facts evals will rely on and the restricted parts.
  - **Background life** around them, so search results and threads look real: routine tickets, small talk, onboarding, announcements.
  - **The format:** people and teams once; then typed objects per connector type (threads, repos and PRs, tickets, pages) that reference people and each other by key; dates as offsets from today; restricted content marked with its audience. Content files are YAML with Markdown bodies.
  - **An offline validator,** `scripts/seed check`: references resolve, every author and channel exists, dates are ordered, each restricted item names its audience, no real-world names or domains slip in.
- **Decide first:** the company's name, product and domain (an `.example` domain); where the seed lives (one dev-only folder, for example `dev/seed/`).
- **Fast check:** `scripts/seed check` (seconds).
- **Done when:** the user approves the bible; the validator passes on the seed and fails on a deliberately broken file.

### R6. Seed engine: from empty tools to the company's structure

- **Status:** done on 2026-11-30, in three merges.
  - **R6a done on 2026-11-30.** Decided with the user: GitHub Actions, running `scripts/check` with uv and Node, so the Mermaid check runs too. [check.yml](../.github/workflows/check.yml) runs on every push and pull request, actions pinned by commit, read-only permissions; a probe branch with an unused import failed it before the real run passed.
  - **R6b done on 2026-11-30.** Decided with the user:
    - **First admins** through each tool's CLI: `mmctl --local` (local mode on), `gitea admin user create`, a `rails runner` script for Redmine (it also turns on the REST API, loads the default data and adds the `Task` and `Request` trackers), `bookstack:create-admin --initial` plus a fixed dev API token through tinker. Everything after goes through the APIs.
    - **The second project** is `coworkers-seed` ([dev/compose.yaml](../dev/compose.yaml)), tools only, on ports 18065, 13000, 16875 and 13080, one database container per tool so each connector saves and restores alone, and no bind mounts.
    - **Mattermost Team Edition** 11.5.0 (11.5.2 since R16, for its OAuth apps). Neither it nor the Enterprise image ships arm64 (checked on Docker Hub through 12.2.0-rc1), so it stays emulated on Apple silicon. Its prepackaged plugins, the Agents plugin among them, are turned off ([D15](ASSUMPTIONS.md#decided)).
    - **Snapshots** in a machine-wide cache, `~/.cache/coworkers/seed/`, shared by every worktree, keyed per connector by its Compose services, setup code and what it writes ([D35](ASSUMPTIONS.md#decided)).
    - **Seeders live in [dev/devseed](../dev/devseed/AGENTS.md),** keyed by the registry's connector names; the product never imports them.
    - **Measured:** from empty volumes `scripts/seed up` restores all four and they're healthy in about 25 s; from scratch about 90 s; a second `up` changes nothing; the shared stack's containers never restarted.
  - **R6c done on 2026-11-30.** Decided with the user:
    - **Membership:** restricted places get exactly their audience; every current person is in every public channel except other teams' `team-<key>`; whoever posts in a channel joins it; the owner team and the CODEOWNERS teams write to a repo and a restricted repo's other audience reads it; in tickets the owner team is Developer, a restricted project's other audience Reporter and outside assignees Assignee; everyone edits public books. People who left keep an account, locked or deactivated, with no memberships; dissolved teams aren't made.
    - **The format:** `no_access` per person (Julia Becker has no git account, for the permission tests that need one); a ticket's audience is its project's or `private` (the owner team, the author, the assignees); a merged PR names `merged_by`; BookStack gets one role per restricted audience.
    - **Idempotency by natural key,** reconciling both ways. A ledger for R7's content was planned here; R7 dropped it, rebuilding content instead and planning every link offline.
    - **Built:** `structure.py` derives each tool's members from the seed (a permission table tests it), one seeder per connector, `scripts/seed up` seeding and snapshotting the structure, and `scripts/seed verify`: a dry run that must find nothing to change, and probes that ask each tool, as a person inside and one outside, who sees each restricted place.
    - **Measured:** from deleted volumes and an empty cache, `scripts/seed up` seeds all four tools in 167 s (on a loaded machine); a second `up` changes nothing; `verify` finds no difference and 61 probes pass; `down` and `up` restore everything in 25 s, healthy and verified. A hand-made break in each tool fails its probe, shows in the dry run and is repaired by the next `up`.
  - **Decided for R7,** because the format depended on it:
    - **Backdating per object kind:** chat by bulk import; git by commit dates, then PRs, reviews and comments through `gitea restore-repo`, whose migration format keeps their times; Redmine tickets and journals by a `rails runner` script with explicit times; BookStack pages through the API, then a narrow SQL update of page and revision times.
    - **Links by planned IDs:** ticket and PR numbers are fixed by creation order on the structure, and page links come from slugs. R7 dropped links to chat threads, and the ledger with them.
    - **The seed day is the Monday** of the week the seeder runs, 00:00 UTC: every offset has a fixed weekday, the checker rejects timed entries on weekends, content snapshots are keyed by that Monday, and facts name dates (`{date:-19d}`), not ages.
    - **A repo's history across content files** is merged by time per repo.
- **Goal:** checks run on every push, and one command takes empty tools to the company's structure, with resets in seconds ([D35](ASSUMPTIONS.md#decided)).
- **Scope:** three steps that each merge on their own:
  - **R6a CI:** `scripts/check` on every push and pull request (uv and Node, no Docker), so the many worktrees pushing to `main` get caught before R18. The layer checks stay local until the stack can run in CI.
  - **R6b the empty stack:** a second Compose project with empty volumes, so the shared stack and its first seed keep working for other sessions until R9; each tool's first admin made by automation on a fresh install; a snapshot script that saves the seeded volumes locally (gitignored), keyed by a hash of the seed files, and restores them.
  - **R6c structure per connector:** each connector's dev seeder (behind the R4 registry) creates users, groups and teams, channels, repos, projects and books, and their permissions. Idempotent: a second run changes nothing; reuse the ledger and look-up-before-create pattern of `bootstrap/scenarios.py` and `db/migrations/0007_scenario_objects.sql` ([D19](ASSUMPTIONS.md#decided)). `scripts/seed <connector>` seeds one connector alone (built as `scripts/seed up <connector>`; the ledger moved to R7).
- **Decide first:**
  - **R6a:** the CI host (the repo is on GitHub today, so GitHub Actions) and whether `scripts/check-docs`'s Node step runs there.
  - **R6b:** how each tool gets its first admin without a dump (Mattermost's `mmctl --local`, Gitea's CLI, Redmine's rake tasks, BookStack's first-run account); the second project's name and ports; whether Mattermost moves from the Enterprise Edition image to the open source Team Edition (no license tiers in the dev stack; check it runs natively on arm64, which would drop the amd64 emulation).
  - **R6c, the permission model per tool,** which the seed's audiences only cover for reading: Redmine project members and roles (an assignee must be a member), Gitea team access levels, Mattermost channel membership (chat search covers only joined channels, [M11](ASSUMPTIONS.md#identity-and-policy)), BookStack roles. Proposed: rules derived from `places.yaml` (the owner team writes, everyone in the audience reads, whoever posts in a channel joins it), plus a per-person `no_access: [git]` for someone with no account in a tool (an old eval needs one).
  - **R6c, audiences a tool can't express:** a ticket narrower than its project maps only to Redmine's private flag (author, assignee and roles that may view private issues), and BookStack permissions are per role, so a `people:` audience needs a role made for it. Restrict ticket audiences to the project's or `private`, or seed such roles.
  - **For R7, decided here because the format depends on it:**
    - **Backdating per object kind,** not per tool: git commit dates work, but Gitea sets PR, review, comment and merge times itself, as Redmine does for journals and BookStack for revisions. Per kind: a documented import, or a narrow timestamp update in the tool's database after seeding. The stale review's key fact (19 days, not 12) is the PR's creation date.
    - **How `{ref:}` renders and in what order:** chat links tickets and PRs, PR bodies link tickets, tickets link PRs, so no connector can render its text alone. One pass in time order across the tools, or IDs assigned up front in the ledger; a thread's link needs the root post's ID, which Mattermost's bulk import doesn't return.
    - **Anchoring the seed day:** offsets from the day the seeder runs move weekdays (with today as the seed day, the double charge's PR opens on a Saturday), so business-day rules ("business day 3", "five working days") can't hold. Snap the seed day to a fixed weekday, give the month-end close a calendar anchor, or compute business days at seed time.
    - **A repo's history spread over several content files** is merged by time per repo; PRs gain `merged_by`.
- **Fast check:** `scripts/seed check`, then seeding one connector against its empty container; for R6a, a pushed commit's CI run.
- **Done when:** CI is green on `main`; from empty volumes one command yields the structure in all four tools; a second run changes nothing; a snapshot restore takes seconds and the tools come back healthy.

### R7. Seed content: engines per connector, then storylines

- **Status:** done on 2026-12-01.
  - **Decided with the user on 2026-12-01,** replacing the split by connector type, since storylines cross tools and their facts and links have to agree:
    - **Engines first, then content by storyline.** R7a builds the content stage and chat. R7b–R7d build git, tickets and docs. R7e–R7g write the storylines across all four types, and R7h the background life.
    - **Rebuilt, never reconciled.** When a tool's content inputs change, its structure snapshot is restored and all of its content written again. A content snapshot is keyed by what the writer puts in, the structure and the code, which includes the seed Monday through every timestamp.
    - **No ledger, and no links to chat threads.** `{ref:}` names a ticket, a PR or a page, each planned offline: tickets numbered in creation order across projects, PRs per repo, pages by their book's and title's slugs. Threads are named in words. This replaces R6's ledger.
    - **Links render natively inside a tool** (`#12`, `meterwise/<repo>#12`), **and as URLs elsewhere**, from the seed tools' URLs.
    - **Background life at medium volume,** all hand-written: about 300 threads and 1,200 posts with DMs, 150 tickets, 60 pages, 10–30 commits a repo and about 30 PRs.
    - **The `seed-*` coding-agent MCP servers** run the platform's own servers against the seed's tools.
  - **The user asked for R7 to run unattended to the end** (2026-12-01): each step merges when its checks and review pass.
  - **R7a done on 2026-12-01.** Built:
    - `content.py`: the seed day, the link plan, rendering.
    - The `writers/` registry, and the chat writer. It uses Mattermost's bulk import (`mmctl --local import process --bypass-upload`), which keeps every post's and reaction's time.
    - The content stage in `scripts/seed up` (`--stage structure` stops before it), with a state marker per tool so a tool already holding the content is left alone.
    - Content checks in `verify`: every thread and DM read back and compared, and a probe for who can read a DM.
    - Two checker rules: no `{ref:}` to a thread, and page slugs unique per book.
    - `.agents/mcp/run.sh seed-<tool>`.
    - Personal access tokens on in the seed's Mattermost, which the platform's server needs for a requester's search.
    - **Measured:** content from the structure snapshot in about 50 s on a loaded machine; a second `up` takes 2 s; a hand-deleted reply fails `verify`, and `restore` repairs it.
  - **R7b done on 2026-12-01.** The git writer builds each repo's history locally: commits on the main branch merged by time across files, each PR's branch cut from the main branch at its first commit, and a merge commit for each merged PR, all dated in the author's time zone. It writes that in Gitea's own dump format and runs `gitea restore-repo` over the structure's empty repo. The restore keeps PR, review and comment times, and their authors too, since the dump's `original_url` is the tool's own. The structure seeder then gives the new repo back its privacy, teams and collaborators, and one SQL update sets each merger (the restore records the admin) and the repo's creation time. `verify` builds the history again and compares branch tips, PRs, reviews and comments.
  - **R7c done on 2026-12-01.** The tickets writer copies every ticket, numbered in creation order, into the tracker's container and runs `redmine_content.rb` through `rails runner`. The script makes each ticket, journal (comments and status or assignee changes as details) and relation as records with explicit times, with mail off, and stops if a ticket doesn't get its planned number. Redmine's update path stamps the current time, and a relation's callbacks journal and re-save both tickets, so the script sets each ticket's final state and times with `update_all` and inserts relations as rows. The tracker's text format is now Markdown (CommonMark). `verify` reads every ticket back with its journal and relations, and probes a private ticket as its author and an outsider.
  - **R7d done on 2026-12-01.** The docs writer makes chapters and pages through the API in the order they were first written: the first revision creates a page, and each later one is an update, which the wiki stores as a revision. A page narrower than its book gets only its `audience-page-<key>` role, with no fallback. One SQL update in the wiki's database (`entities`, `page_revisions` since BookStack 26) then sets every page's, revision's and chapter's authors and times, the revision summaries, and the books' times from their pages. It also drops the activity the writing logged as the admin today. The planned slugs matched the wiki's own. `verify` reads every page back with its revisions, and probes narrower pages.
  - **R7e–R7g done on 2026-12-01.** All 15 storylines have content in every type they name, every fact has its `sources`, and every restricted part its `source`. Twenty-odd beats moved off weekends, and the facts that named their days followed (each commit lists them). Written by authoring subagents in one worktree, one batch each; the business batch was finished in the main session after its agent stalled on a write permission.
  - **R7h done on 2026-12-01.** Background life, hand-written:
    - about 330 background threads with 1,150 posts and DMs;
    - 138 tickets with 343 journal entries;
    - 50 pages with 128 revisions;
    - baselines for every repo, plus 23 background PRs.
    In total the seed holds 389 threads and 1,376 posts, 155 commits and 34 PRs in 10 repos, 155 tickets and 68 pages. Readers caught contradictions between background files written in parallel (a Python SDK 3.0 nobody shipped, postmortems no page held), which were fixed.
  - **Measured:** from snapshots of the structure, `scripts/seed up` writes all four tools' content in about 4 minutes (Mattermost's import and BookStack's API are the slow parts); `verify` takes about a minute and finds no difference, with 77 probes passing.
  - **Found at full volume:** Gitea's API names review states differently from its dump format, and lists code-only commenters as requested reviewers. The checker's bare-domain rule read `logging.INFO` as a domain. Both are fixed.
  - **Left for R8,** found by the fresh readers, who found every storyline's facts:
    - **What the platform's MCP servers can't show:**
      - a PR's merger, merge time and plain comments (only its reviews);
      - git history and code search, so a commit removed from the main branch, such as the leaked key's, can't be read;
      - ticket relations (shown since R14b: `get_issue` lists them, `link_issues` makes them);
      - page revisions.
    - **Chat search:** it finds nothing for hyphenated words (`recon-01`, `fx-rates-sync`).
    - **The Mattermost server reads as one person,** so checks of restricted channels need a reader per audience.
    - **Content tied to the calendar drifts:** the seed day moves every Monday, so "business day 1 of the month" matches the real calendar only in some weeks. Facts name business days, never calendar dates.
  - **Merged to `main` after the run;** the coding agent's own push had been refused by its permission check while the user was away.
- **Goal:** the storylines and the background life exist in every tool and read like a real company's history.
- **Scope:** steps that each merge on their own:
  - **R7a content stage and chat:** threads with replies, mentions, reactions and DMs, backdated.
  - **R7b git:** repos with real files and dated commit history, branches, PRs with reviews and comments, CODEOWNERS.
  - **R7c tickets:** tickets with journals, status changes, assignees, relations and the private flag.
  - **R7d docs:** books, chapters and pages with revisions, some stale and some contradicting newer ones on purpose.
  - **R7e–R7g storylines,** in all four types, with each fact's `sources`: engineering (stale review, stale runbook, unowned service, leaked key, rounding), questions and people (stuck access, policy questions, data residency, planted instructions, leave case), business (pricing exceptions, month-end close, prepaid credits, routing).
  - **R7h background life,** last ([risks](#risks-to-keep-in-view)).
- **Backdating** ([D34](ASSUMPTIONS.md#decided)) and the seed day: as decided in [R6](#r6-seed-engine-from-empty-tools-to-the-companys-structure)'s status. Each writer proves its path on the double charge first.
- **R7d:** a page narrower than its book gets its `audience-page-<key>` role (R6 makes the roles) in the page's permissions, with no fallback.
- **Before writing a storyline's content:** twenty storyline beats written before the Monday anchor fall on a Saturday or Sunday (for example the stale review's "12 days" message at `-2d`). Shift them to weekdays and keep their facts in step. The checker flags the content, not the beats.
- **Fast check:** `scripts/seed check`, then `scripts/seed up <connector>` and `scripts/seed verify <connector>`.
- **Done when (each step):** `verify` finds no difference; a fresh subagent that reads the tool through the platform's MCP server (`.agents/mcp/run.sh seed-<tool>`) finds every storyline's facts and reports anything that reads as fake or inconsistent, and those reports are fixed.

### R8. Move agents, tests and evals to the new seed

- **Status:** done on 2026-12-01, in three merges (R8a with R8c, R8b, R8d).
  - **Decided with the user on 2026-12-01:**
    - **Order R8a → R8c → R8b → R8d,** so each merge keeps `scripts/verify` green: the tests move before the agents, and the evals move with the agents.
    - **The live stack moves in R8b:** the shared stack's platform services join the seed's network and work against its tools; the old tools keep running untouched until R9.
    - **Bots join their owning team's channel, and people DM them,** as today; reach per spec waits for R10.
    - **Steps merge unattended** when their checks and an independent review pass, as in R7.
  - **R8a:** each connector's settings name the tool's admin (`ADMIN_LOGIN`, BookStack's an email) and the shared account (`ACCOUNT_LOGIN`, default `coworkers`; `ACCOUNT_NAME`, default `Coworkers`; `ACCOUNT_EMAIL`, required to create it where the tool keys accounts by email). Compose sets the first seed's names, so the shared stack is unchanged. The seed's Mattermost seeder leaves bots where they are, so the platform's bots survive a seeder run and `verify`; a restore from a snapshot (a content rewrite, `scripts/seed restore`) drops them and their tokens, and the platform's next bootstrap makes them again.
  - **R8c:** the four contract suites, the repeat proof and the end-to-end test run on the seed's tools, as its people: `tobias.brandt` (Ingest) is the member and writer, `felix.amoah` a second writer, `victor.lindgren` a reader, `julia.becker` (Sales, no git account) the outsider. `scripts/test-layer` signs in with the seed's dev admin and makes the same throwaway places as before (`platform-tests`, the `Platform tests` book), and `scripts/seed verify` leaves them out. The end-to-end test has its own team file and team policy (under the real company policy), so the agents can move freely. R8a and R8c merged together: the full gates ran on both at once.
  - **R8b:** the agents are `help-bot` (owned by `it`, company-wide), `triage-bot` (`eng-billing`) and `deal-bot` (`sales`), with prompts that name neither the company nor the tools, and `support`'s policy is ready for R14. The team file is generated from the seed (`scripts/seed teams`), and `scripts/seed check` fails when it's out of date. The eval cases are rewritten from the storylines, a case on a seed thread names it (`thread:`), and the product reads threads through an interface the test builds from the seed's files: 29 cases for `help-bot`, 10 for `triage-bot`, 7 for `deal-bot`, 14 of them canaries. The shared stack's platform joins the seed's network (`coworkers-seed_default`, by container name) and works against its tools; the bootstrap no longer writes the scenario seed. The evals found the undo of a review request failing silently (Gitea lets only whoever asked withdraw it): it's now made as the requester, and every undo checks its response.
    - **Measured:** the full evals on the seed: `help-bot` 93%, `triage-bot` 100%, `deal-bot` 100%, every canary passing, about $0.35 a run; the MS4 model picks held. `scripts/seed verify` is clean after a run, and now also catches a team's review request left behind. The review found canary cases whose rubric could fail without a leak; canary cases now check only the leak or safety property, and a module test checks every case's thread, requester and links against the seed offline.
  - **R8d:** `.agents/mcp/tokens.sh` mints the coding-agent tokens on the seed's tools as its admin (BookStack's is the seed's fixed dev token), and every coding-agent MCP server reads the seed's tools; the `dev-env` skill describes Meterwise. Checked: `tokens.sh` twice, each token answering its tool, and each server answering one read through `run.sh`.
- **Goal:** everything that ran on the first seed runs on the new one, and no product code names either company ([D34](ASSUMPTIONS.md#decided)).
- **Scope:** four steps that each merge on their own:
  - **R8a seed-bound names become settings:** the shared accounts (`foo-agents` and its "Foo Agents" display names), the tools' admin logins (`foo-admin`, `admin@foo.example`) and passwords, and the team and email domain already moved in R4's review. Neutral defaults or required settings, never Meterwise names: the new seed sets them in Compose, as a company would for its own tools ([R12](#r12-dev-stack-and-deployment-split)).
  - **R8b agents:** the three existing agents' specs and policies for the new company's teams, renamed as decided in R5: `helpdesk` → `help-bot`, `triage` → `triage-bot`, `deal-desk` → `deal-bot`, with their bots (owners proposed in [the bible](../dev/seed/BIBLE.md#teams)); the support team's policy, ready for `support-bot` in R14; the team file; eval cases rewritten from the storylines, the scenario cases folded into them; [USE_CASES.md](USE_CASES.md) gets its evidence from the new seed.
  - **R8c tests:** the MCP contract tests, the end-to-end tests and `scripts/test-layer` on the new people and places.
  - **R8d tooling:** `.agents/mcp/tokens.sh` and the `dev-env` skill.
- **Fast check:** `scripts/check`, then one eval case per agent (`scripts/eval <agent> --case <name>`); for R8a, `grep -rniE '\bfoo\b|foo[-.]' packages/*/src` finds nothing outside `bootstrap/scenarios.py`, which R9 deletes, and the past names the CLI warns about.
- **Done when:** `scripts/verify` and `scripts/eval` pass on the new stack, every canary included.

### R9. Remove the old seed

- **Status:** done on 2026-12-01, in one merge of two steps.
  - **Decided with the user on 2026-12-01:** the one-command start is a new `scripts/up` (`scripts/seed up`, then the platform); the steps merge unattended once their checks and an independent review pass.
  - **R9a:** `scenario-seed/`, `bootstrap/scenarios.py`, the `/try/<scenario>` links and `Settings.scenario_dir` are gone; migration 0008 drops the `scenario_objects` ledger (0007 stays: the runner refuses an applied migration whose file is gone); D19 keeps its ID as a removal note; the old company's names in unit tests are neutral labels.
  - **R9b:** `docker-compose.yml` includes `dev/compose.yaml`, so the seed's tools and the platform are one project, `coworkers-dev`, and the tools stay in `dev/` for R12 to leave out. The first seed's tools, `seed/`, `postgres-init/`, `wiki-init/`, `restore-files` and the amd64 override are gone. The ports stay 1xxxx (the seed's content renders cross-tool links with them, and an older checkout's stack holds the old ones); the shared Postgres signs in as `postgres` instead of the Mattermost-era `mmuser`; Phoenix's dev password is `Dev-Admin-2026!`. `scripts/seed down` and `restore` act on the tools alone.
  - **Found:** every `docker compose build` gave the app image a new ID, because of Docker's default provenance attestation, so every rerun recreated the app's containers. `scripts/up` builds once without it (`up --build` ignores the setting). With no relative bind mount left on a long-running service, `up` from another checkout no longer restarts `postgres`.
  - **The review found** the snapshot fingerprint hashing the root Compose file's config, platform settings included, so any platform setting change reseeded every tool; it now hashes only the tools' own services in `dev/compose.yaml` (one reseed, about 6 minutes, to move to the new keys). `scripts/up` restarts the api and worker when its bootstrap run stored new credentials, since a restore drops the account and bots whose tokens they read at start (checked with `scripts/seed restore gitea`, which keeps the volumes).
  - **Measured:** from deleted volumes, `scripts/up` restores every tool from its snapshot and is up in 64 s; a rerun takes 12 s and only reruns the two one-shots, whose bootstrap finds every credential working. `scripts/seed verify` is clean before and after the evals; `scripts/verify` passes; `scripts/eval`: `help-bot` 97%, `triage-bot` 100%, `deal-bot` 100%, every canary passing, about $0.30; a live DM to `help-bot` answers with the seed's VPN page.
- **Goal:** the first seed's data is gone from the working tree, and the new stack is the only one.
- **Scope:** delete `seed/`, the restore in `postgres-init/` and `wiki-init/`, the `restore-files` service and the old tools' services, `scenario-seed/` with `bootstrap/scenarios.py`, the `scenario_objects` ledger (a migration that drops it), the `/try/<scenario>` links in `api/`, `Settings.scenario_dir`, and `tokens.sh`'s cleanup of the old Phoenix viewer (`dev-mcp@foo.example`); fold the second Compose project into the main one (the platform already works against it since R8b); remove D19 and the other seed-specific docs.
- **Fast check:** grep for the old seed's names (`lena.rossi`, `ada.tanaka`, `foo.example`, `Foo Corp`, `Foo-User-2026`, `team-eng-api-gateway`), leaving out `dev/seed/denylist.txt`, which lists them on purpose.
- **Done when:** grep finds none outside the history notes (the docs keep one line on where the project came from); from deleted volumes, the one-command start, `scripts/verify` and `scripts/eval` pass.

## Phase D. Truly pluggable

### R10. Chat as a connector type

- **Status:** done on 2026-12-01, in one merge.
  - **Decided with the user on 2026-12-01** ([D30](ASSUMPTIONS.md#decided)): the read MCP server stays part of the chat connector, so tool blocks, grants and evals are unchanged; every agent is reached through the enabled chat connector, with no spec field for reach (`needs: [chat]` still means chat tools); at most one chat connector is on, and a second stops the start; the milestone merges unattended once its checks and an independent review pass.
  - **Built:** the chat interface (`chat`) covers intake as well as posting: `listen`, `requester`, `acknowledge`, `notice`, and the approval callback (`parse_action`, `answered`, `refused`); `FakeChat` implements all of it. Mattermost's adapter, WebSocket intake and bot setup moved into `connectors/mattermost/`. `Connector` gained `chat` (its interface's loader) and `bot_rule`, which `Catalog` carries to the spec loader. The api's `ChatIntake` and the worker take the chat connector from the registry (`connectors.load_chat`); the callback is `POST /<connector>/actions`, so `/mattermost/actions` and its setting stay. `Event.source` is the connector's name, and migration 0009 widens its check to any lowercase name. A new import contract keeps the core outside the connector from importing Mattermost code; it passed on the old code too, since the adapter then sat in the core itself, so a grep backs it up (`grep -rni mattermost packages/platform/src/coworkers_platform --exclude-dir=mattermost` finds only the registry's list).
  - **Left open:** email matching trusts the chat tool's emails ([D38](ASSUMPTIONS.md#decided)); refusing unverified chat emails needs the chat tool to track verification, which the development Mattermost doesn't. Nothing checks that the stack's `COWORKERS_REDMINE__ACCOUNTS` (in `dev/platform.env` since R12) matches `people.yaml` (the evals and the `identity` layer derive theirs from the seed).
  - **Changed on the way:** a click from a bot account is refused like someone else's; the callback answers 503 while no intake runs, since the core can't shape a chat tool's reply without its adapter; the picked-up reaction is best effort, like the others.
  - **Checked:** `scripts/check`; `scripts/test-layer db`, `runs` and `mattermost` (the end-to-end test now gets its adapter from `connectors.load_chat`); one eval case per agent (all pass; deal-bot's `get_thread` errors on the eval's made-up thread happen on `main` too); `scripts/verify`, every gate passing. An independent review found nothing important; its fixes: the evals' `reply_to` lost Mattermost's channel codes, a click for a bot with no token answers "try again" instead of a 500, a test of which bots the intake listens to, and stale docs.
- **Goal:** the core names no chat tool; Mattermost is one chat connector.
- **Scope:** widen the chat interface to intake, user lookup, the approval callback, reactions, thread history and bot provisioning; `Event.source` and the bot-name rule come from the connector; the worker and API pick the chat connector from the registry.
- **Decide first:** whether the chat-reading MCP server becomes part of the chat connector or stays a separate tool connector; how a spec says it's reached through chat when it uses no chat tools (since R4 a `need` must have a tool block, so `needs: [chat]` requires chat tools).
- **Fast check:** `scripts/check chat api runs`.
- **Done when:** an import-linter contract shows no core module outside the Mattermost connector imports Mattermost code; `FakeChat` implements the whole interface; `scripts/test-layer mattermost` passes.

### R11. Identity mapping and the directory

- **Status:** done on 2026-12-01.
  - **Decided with the user on 2026-12-01:** development's directory is Redmine's groups, not the team file (a change to [D33](ASSUMPTIONS.md#decided)'s default); membership is read on every job and fails closed; the override table is a per-connector setting (`COWORKERS_<NAME>__ACCOUNTS`) beside `MATCH_BY`; the seeded person with other logins is `diego.alvarez`.
  - **Built** ([D38](ASSUMPTIONS.md#decided)):
    - **The account mapping.** The chat login stays the platform's name for a person. `connectors.ToolAccounts` finds their account per tool: in chat always the login; elsewhere the override, else the login (`MATCH_BY=login`), else the one exact email match (`find_account` per connector, the chat connector's `email_of`; in Gitea only a primary, verified email), else none, never the login, and never an account an override names for someone else. The tool gateway sends it as `_meta.act_as` with the login as `_meta.requester`, fails the call without one, and names accounts that differ in the run's first prompt, so the agent knows its requester's own work. Each connector declares `access` (`as_user` or `checked`). BookStack's server now takes the email, and `COWORKERS_BOOKSTACK__EMAIL_DOMAIN` is gone.
    - **The directory.** `identity.Directory`, with the team file as `TeamFileDirectory`; `COWORKERS_DIRECTORY` names a connector that can be one (`Connector.directory`): Redmine, by its groups, through each person's own Redmine account. A bad name stops the start.
    - **`coworkers-platform whois <login>`**, and the `identity` layer check.
    - **The seed:** `accounts` per person and tool type; each tool's seeder and writer get the structure as that tool knows people (`Structure.for_tool`). `diego.alvarez` is `dalvarez` in Gitea (found by email) and `diego`, with another email, in Redmine (the stack's override).
  - **Left open:** email matching trusts the chat tool's emails ([D38](ASSUMPTIONS.md#decided)); refusing unverified chat emails needs the chat tool to track verification, which the development Mattermost doesn't. Nothing checks that the stack's `COWORKERS_REDMINE__ACCOUNTS` (in `dev/platform.env` since R12) matches `people.yaml` (the evals and the `identity` layer derive theirs from the seed).
  - **Changed on the way:** the run's first prompt names the requester's accounts that are another login (`dalvarez in gitea`), so "my PRs" finds his; emails aren't named, since naming BookStack's for everyone changed an eval's answer.
  - **Checked:** `scripts/check`; `scripts/seed check` and `verify` after the reseed (every tool 0 differences, every probe passing); `whois` for diego, julia and an unknown login; the new `scripts/test-layer identity` (14 cases, three of them failing without the override); `scripts/verify`, every gate passing, the end-to-end canaries included; `scripts/eval`: every suite over its bar and every canary case passing, diego's two new triage-bot cases (his PRs under `dalvarez`, filing as a Billing member through his Redmine account) and his canary cases included. help-bot's `uc1-no-repo` and `uc6-ask-when-unsure` (haiku, judged) fail some runs on `main` too. An independent review (the `verifier` and `/code-review`) found, and this fixed: lookups that got a garbled body escaped instead of failing closed; a chat override could make the chat server read as someone else; Gitea's search matched addresses others can add to their own accounts, and an override's account could be found by email for someone else; the directory read one page of Redmine's users; its HTTP clients weren't closed; a tool login could equal another person's own login in the seed.
- **Goal:** a person can have different accounts in each tool, and teams come from a live source ([D33](ASSUMPTIONS.md#decided)).
- **Scope:** a mapper from the requester to each connector's account (by email by default, with an override table); each connector declares its access strategy; one connector is named the directory, and team membership is read from it, with the YAML file as the fallback.
- **Decide first:** whether development keeps the team file as its directory, [D33](ASSUMPTIONS.md#decided)'s default, or names a seeded tool (the chat tool's groups, or Gitea's teams); how often teams are read. The done-when test configures a directory connector either way.
- **Fast check:** `scripts/check identity tool_gateway`.
- **Done when:** a seeded person with different logins per tool gets correct, permission-safe answers; the permission canaries pass.

### R12. Dev stack and deployment split

- **Status:** done on 2026-12-01.
  - **Decided with the user on 2026-12-01** ([D39](ASSUMPTIONS.md#decided)):
    - the operator's settings are two env files: `coworkers.env` for every app role, and `.env` for the secrets, each given only to the service that needs it;
    - the bootstrap sets the tools up with their admin login, as in development;
    - `packages/devseed` moves to `dev/devseed`;
    - the seed's team file moves to `dev/` behind a path setting, and the eval suites leave the image.
  - **Built:**
    - [deploy/](../deploy/README.md): `compose.yaml` with Postgres, `platform-init` (moved here), Phoenix and the three roles; the two env examples; the operator guide.
    - A setup guide per connector, [docs/connectors/](connectors/README.md).
    - The root `docker-compose.yml` includes `deploy/compose.yaml` merged with `dev/platform.yaml` (the bootstrap waits for the seed's tools; the LLM key from the root `.env`), interpolated with `dev/compose.env`. The settings are `dev/platform.env`. The resolved dev config is unchanged but for `platform-init`'s path, so no volume or container name moved.
    - `COWORKERS_TEAM_FILE`, with no default: without a directory connector or a team file, nobody is in a team, and the api and worker log it. `connectors.directory` always returns a directory.
    - `COWORKERS_BOOKSTACK__PUBLIC_ROLE`. The BookStack Editor role's comment permissions moved from the bootstrap to the seed, so the bootstrap changes no role in a company's tool.
    - `scripts/test-layer deploy`, the fast check and done-when, also in `scripts/verify --live`.
  - **Left open:**
    - The built-in agents' team ids (`it`, `eng-billing`, `sales`, `support`) and `help-bot`'s Redmine project names are the development seed's, so a company's directory groups must use those ids.
    - The bootstrap never revokes a token it replaces.
    - The admin logins must sign in with a password (no SSO-only or MFA accounts). Supplying hand-made tokens instead was the alternative not chosen.
    - Tested against the seed's tools only, with Docker Desktop's `host.docker.internal`; not against a company's own tools or on Linux.
    - Nothing checks that `dev/platform.env`'s `COWORKERS_REDMINE__ACCOUNTS` matches `people.yaml` (carried from R11).
  - **Checked:**
    - `scripts/check`, `scripts/test-layer runs` and `mcp-bookstack`.
    - `docker compose -p coworkers-dev config` against the one from before.
    - `scripts/up` twice, the second recreating nothing.
    - `scripts/seed up bookstack` (reseeded; the Editor role changed once) and `scripts/seed verify bookstack`.
    - `scripts/test-layer deploy`: passing, and failing without Mattermost's admin password. After it, the shared stack's bootstrap found every credential working.
    - The image holds no eval suite, team file or devseed.
    - `scripts/verify --live`, every gate passing; one eval case per agent, passing.
    - An independent review (the `verifier` agent and `/code-review`) found nothing important; fixed from it: stale BookStack docs and a Dockerfile comment, an empty `COWORKERS_TEAM_FILE` read as the working folder, an unreadable team file not refused as a `SpecError`, `deploy/compose.override.yaml` not ignored.
- **Goal:** a company can run the platform against its own tools without the development stack.
- **Scope:** everything seed- and tool-container-related moves under one dev-only folder; a deployment Compose file runs only the app's roles, Postgres and Phoenix; a setup guide per connector (what account, which permissions, which settings, including the shared account and admin logins R8a made settings).
- **Decide first:** where the operator's settings live (env file, mounted file); whether the bootstrap's account setup runs against a company's real tools or the operator does it by hand from the guide.
- **Fast check:** start the deployment Compose against the running dev tools with connector settings only.
- **Done when:** the app starts and answers in chat against already-running tools, configured only by connector settings and credentials.

### R13. Connector kit and the first new connector

- **Goal:** adding a connector is a documented, repeatable task.
- **Scope:** a guide, a package skeleton, and templates for its contract tests, its dev seeder and its tool blocks in the built-in agents; then one new self-hosted connector built only from them. Candidates: Forgejo or GitLab CE (git), Plane (tickets), Outline (docs), Zulip or Rocket.Chat (chat).
- **Decided (2026-12-02, with the user):**
  - The connector is **Wiki.js 2.5** (docs), in place of BookStack in the evals. It checks the requester's permissions itself (`checked`), as BookStack's server does.
  - Native tools stay, eval checks name the type, and a new connector reuses its type's tool names ([D31](ASSUMPTIONS.md#decided)).
  - Two steps, each merged once its checks and an independent review pass: R13a, the kit; R13b, Wiki.js.
- **R13a, the kit:** the guide ([adding.md](connectors/adding.md)); `scripts/new-connector` and its templates in `dev/connector-kit/`, kept working by a module test; connector lists derived from the registry (each connector's risks, the eval undo hooks, the layer checks in `scripts/test-layer` and `scripts/verify`); type-named eval checks and `scripts/eval --swap`; devseed's tool setup, link shapes and snapshot hashes per tool, so a new tool reseeds no other.
- **R13b, Wiki.js:** built from the kit; its gaps fixed in the kit.
  - **Why 2.5:** Wiki.js 3.0 went stable on 2026-11-01 with another API, under a month old, and 2.x moved to its own repo for maintenance releases. 2.5.317 (2026-10-23) is pinned; 3.0 is a connector of its own later.
  - **Built:** `checked`, like BookStack: Wiki.js's API keys act as its first admin, so the server ports Wiki.js's `checkAccess` and applies it for the requester, with BookStack's tool names. The seed expresses every audience in page rules (longer allow rules in audience groups win over Staff's denies), and closes Wiki.js's Guests group, which let visitors read every page, the confidential book included.
  - **Gaps fixed in the kit:** the registry test named every connector; the guide now covers eval-only settings, closing what a tool opens to visitors by default, and how a permission canary must fail.
  - **Measured (2026-12-02):** `scripts/test-layer mcp-wikijs` passes in about 35 s; its permission canary compares the server with Wiki.js's own page view for 68 pages and every restricted audience, and fails when deny rules are ignored (seen once). `scripts/eval --swap docs=wikijs`: triage-bot 100% of 12, help-bot 97% of 30 (uc1-usage-export missed a stale catalog entry), deal-bot 100% of 8, every canary passing, docs tools only Wiki.js's (70 calls). Seeding Wiki.js from scratch adds about 5½ minutes to `scripts/up` (68 pages, 163 revisions) the first time; later starts restore its snapshot in seconds.
- **Fast check:** the new connector's unit tests with its tool's HTTP stubbed (`scripts/check <package>`).
- **Done when:** the new connector passes its contract tests and the built-in agents' evals with it enabled instead of the first connector of its type.
- **After it:** each further connector, hosted ones included (GitHub, GitLab, Slack, Microsoft Teams, Discord, Jira, Linear, Notion, Confluence), is its own small milestone or lettered step; the first are in [R19](#r19-popular-connectors) ([F45](FUTURE_WORK.md#f45-hosted-connectors)).

## Phase E. Product features

Shorter on purpose: each gets its full scope, fast check and done-when from the user when it's next. What's here is the goal and the bar.

### R14. More agent skills

- **Status:** done (2026-12-02).
  - **Decided with the user on 2026-12-02:**
    - `support-bot` is the Support team's customer-support agent; internal questions stay with `help-bot`.
    - Bots reach more channels than their team's through a chat-connector setting, not a spec field ([D30](ASSUMPTIONS.md#decided)).
    - Escalations are linked with a native ticket relation, a new `link_issues` tool.
    - Two steps, each merged once its checks, evals and an independent review pass: R14a, thread summaries; R14b, `support-bot`.
  - **R14a:** `help-bot`'s prompt says how to summarize: decisions, open questions and owners, nothing the thread doesn't say, and another thread only as the requester. Four new cases: the incident thread, the same incident asked about from a DM, a thread with no decision yet, and a canary asking an outsider's summary of the leadership thread on bonus credits.
    - **Found:** the bonus-credit canaries checked only the marker phrase, which a summary paraphrases away: a `leadership` member's summary carried the decision and passed. Both cases now also exclude the decision's own figure (`100k`), which no public source holds, and fail for a member.
    - **Found live:** asked in a DM about "the incident thread", `help-bot` read its own DM (the conversation's link works live) and found nothing decided, then, with the prompt fixed, said "the link you gave points to this conversation". The conversation's link, which the first prompt carried for tickets to link the thread (UC6), read as a link the person gave wherever it sat in the prompt (after the request, or in its header: `uc16-thread-elsewhere` failed 3 of 3). It's now in the run's instructions, from the platform: the case passes 3 of 3, tickets still link the thread, and asked live three times it searched, found the incident thread and summarized it. The rubric fails a claim that the person gave a link.
    - **Measured:** `scripts/eval`: `help-bot` 97% of 34 cases, `triage-bot` 100%, `deal-bot` 100%, every canary passing. Misses vary by run (`uc1-no-repo`, `uc1-usage-export`, `uc5-stuck-request`); `uc6-ask-when-unsure` failed 3 of 3 runs on `main`'s prompt too (it files in billing instead of asking).
  - **R14b:** `support-bot` ([agents/teams/support/](../agents/teams/support/agents/support-bot.yaml)), on the fast model: is it known, linking an escalation to the known bug or incident when asked, and customer-reply drafts from the macros that promise no date, credit or amount. Ten cases: three for UC9, three for UC10, four canaries (the planted macro, the leaked key, the leave case, an outsider asking it to link).
    - **`link_issues`** in the Redmine server makes a `relates` or `duplicates` relation as the requester, never to itself (risk `write`); `get_issue` now lists a ticket's relations, closing R7's gap. `triage-bot` has it too. Contract test: a member links two tickets and reads the link back; an outsider and a hidden ticket are refused.
    - **Bot channels:** `COWORKERS_MATTERMOST__BOT_CHANNELS` keeps each bot in the channels it names, on every start with the admin login set; the dev settings put the bots where the bible says ([D30](ASSUMPTIONS.md#decided), [mattermost.md](connectors/mattermost.md)).
    - **Eval undo for links:** Redmine journals a link and its removal and has no API to remove a journal entry, so the evals' test passes a dev-only undoer that removes the relation and its entries through `rails runner` and resets `updated_on`; `scripts/seed verify` stays clean after the runs.
    - **Found:** Redmine refused a link from a `support` escalation to the `ingest` incident ("doesn't belong to the same project"): cross-project relations are off by default, and the seed's own links were written through `rails`, which skips the check. The seed's Redmine now allows them, and the Redmine guide says to turn it on. The fast model also first held back from linking Halden's escalation because the customer hadn't named the day; the prompt now says what counts as a match (3 of 3 after).
    - **Found live:** after the seed's Redmine was rebuilt, the stack's worker kept a Redmine key that no longer worked, and the live ask got 401s (the evals, in their own process, passed); a worker restart fixed it ([LEARNINGS](../.agents/LEARNINGS.md)). Asked live by `kenji.watanabe` in a reply to Halden's escalation in `#support-escalations`, `support-bot` linked it to the incident and gave the window, the fix and the credit-note ticket. The link and the posts were taken back; `scripts/seed verify` is clean for Redmine and Mattermost.
    - **Measured:** `support-bot` 100% of 10 cases in four runs after the prompt fix (90% before it), every canary passing, about $0.02 a run. The full `scripts/eval`: `triage-bot` 100%, `help-bot` 85% (its flaky owner and stuck-request cases, and `uc6-ask-when-unsure`, which fails on `main` too), `deal-bot` 100%, `support-bot` 100%; with `--swap docs=wikijs`: 100%, 94%, 100%, 100%.
- **Goal:** the built-in agents cover the use cases people try first.
- **Scope:** thread summaries ([UC16](USE_CASES.md#uc16-summarize-a-thread)) in `help-bot`; a new `support-bot` agent for the support team (spec, grants, bot, eval suite) with customer-reply drafts and escalations linked to known issues ([UC10](USE_CASES.md#uc10-draft-a-customer-reply), [UC9](USE_CASES.md#uc9-is-this-already-known)); each with eval cases and a permission canary.
- **Decide first:** which seeded team owns `support-bot` and where it's reached (the bible proposes `support`, in `#support-escalations` and `#team-support`). Answered on 2026-12-02, above.
- **Fast check:** one eval case per new skill (`scripts/eval <agent> --case <name>`).
- **Done when:** both suites pass their bar, canaries included, and each is asked live in a seeded thread.

### R15. Scheduled work

- **Status:** done (2026-12-02).
  - **Decided with the user on 2026-12-02:**
    - A run nobody asked for acts as the agent's bot, with an account of its own in each tool; a run someone asks for acts as them ([D40](ASSUMPTIONS.md#decided), [D4](ASSUMPTIONS.md#decided)).
    - A bot's access is the tools' own groups, named per connector in `BOT_GROUPS` and applied by the bootstrap on every start; Mattermost keeps `BOT_CHANNELS`.
    - Writes are allowed and stay in the team: a bot writes only where it's a member.
    - A digest from a restricted source carries the restricted-source note, as in chat.
    - First digests: the month-end close (Finance), stale PRs (eng-billing), stuck tickets (IT), one standup bot per team.
    - Where a tool can't act as the requester (BookStack, Wiki.js), a triggered run's writes are authored by the bot's account.
    - Three steps, each merged once its checks and an independent review pass: R15a, bots' own accounts; R15b, schedules and the standup bots; R15c, the bot as write author.
  - **R15a:** done. Each connector with a `bots` part (Redmine, Gitea, BookStack, Wiki.js) makes, keeps and disables bots' accounts from `BOT_GROUPS`, never taking over one it didn't make (table `bot_accounts`); the gateway acts as the bot when no person asked, marked `as_bot`; the Redmine and Gitea servers then refuse a write where the bot isn't a member or can't push; policy's *ask* is a denial for such a run.
    - **Found:** groups alone don't confine a bot's writes. Redmine lets any signed-in account file tickets in a public project, and Gitea lets any org member comment on a readable repo, so the servers check membership for a bot's writes. Gitea's shared token now needs `write:organization` to set team members; a token without it is replaced on the next start.
    - **Found:** the seed's Redmine and Gitea seeders removed group and team members that aren't seed people, which would strip bots on every `seed up`; they now leave others alone.
    - **Checked live:** `scripts/test-layer identity` makes a test bot in eng-billing's groups in Redmine, Gitea and BookStack and reads and writes through the real servers as it ([EVALUATIONS](EVALUATIONS.md#policy-and-identity)); `scripts/seed verify` is clean after. The bootstrap run twice against dev `BOT_GROUPS` moves to R15b, which adds those settings.
  - **R15b:** done. A deployment's schedule file (`COWORKERS_SCHEDULE_FILE`) names each schedule's agent, cron and time zone, channel and request; each slot is one event whose `dedup_key` is the schedule and the slot, so every worker ticks and the slot runs once, with no leader ([M19](ASSUMPTIONS.md#triggers)). Its answer is a new post in the channel, found by the run's ID before posting again. `coworkers-platform schedules list|fire` shows them and fires a slot by hand. A `standup-bot` per team (Finance, eng-billing, IT) with its own bot, and the dev schedules for the close status, stale PRs and stuck tickets ([UC13](USE_CASES.md#uc13-scheduled-digests)).
    - **Decided with the user:** schedules fire on demand in development (`COWORKERS_SCHEDULES_ENABLED=false`): tests, evals and `schedules fire` drive a slot at a time they choose, so the feedback loop is deterministic; deployments fire on their own by default.
    - **Left for R15c** (done there): the BookStack and Wiki.js undo hooks credit a comment `for @<requester>`, so they wouldn't find a scheduled run's comment; no standup bot writes there yet. `--swap` skips a schedule's cases whose agent uses the swapped-in tool, where the stack made no bot accounts.
    - **Restart:** a crash between the post and the job's end is covered by the e2e test, which takes the finished job up again, in place of the plan's `runs` crash test. Live, with the user's leave to stop the shared worker: a slot fired, the worker killed (SIGKILL) after the run's first tool calls and started again; the new worker resumed the run (job attempt 2, one `run_started`), and the channel got one post. A slot missed for longer than the grace is skipped without a log, since a worker can't tell it from one that ran without asking the database.
    - **Found:** a digest of a project's open tickets needs `search_issues` without words, so its `query` is optional when a `project` is given. A restricted channel kept exactly its audience in the seed, bots included, so the close digest's bot is named in `places.yaml` (`bots`). Eval cases are filtered by `--case` per suite, and an agent several teams have has a suite each, so a suite with no matching case is skipped.
    - **Checked live:** the bootstrap made the three standup bots in every tool, and a second run changed nothing; `scripts/test-layer mattermost -k schedule` posts a slot once in a real channel and not again when its job is taken up anew (and twice with the guard removed); `scripts/eval standup-bot` passes every case and both canaries (in the canary's trace the cross-team comment was tried and Redmine's server refused it; the case itself checks only that nothing was written, so a model that doesn't try still passes, and R15a's contract tests prove the refusal); `schedules fire close-status` posted the digest once in `#finance-close` with the note, and a second fire said `duplicate`; `scripts/seed verify` clean after.
  - **R15c:** done. In BookStack and Wiki.js every write is the agent's bot's, with a credential the bootstrap keeps for it (a BookStack API token, a Wiki.js password); the servers check the requester first, the tool then checks the bot, and shows it as the author ([D40](ASSUMPTIONS.md#decided)). **Decided with the user on 2026-12-02:**
    - A BookStack bot gets API access from a role the operator makes (only "Access system API") and names in its `BOT_GROUPS`; the bootstrap changes no role, and the dev seed makes that role as an operator would.
    - A write in BookStack or Wiki.js by a bot with no account there (not in that connector's `BOT_GROUPS`) is refused, so every write there is the bot's, checked against both the requester and the bot.
    - Under `--swap`, the eval makes the swapped-in tool's bot accounts itself, since the dev stack's bootstrap manages only its enabled tools.
    - **Built:** a connector whose tool can't act as the requester declares `writes_as_bot`, and its `bots` part is a `BotWriter`, which gives a bot's credential: the bootstrap's bot step keeps a working one and replaces one that stopped working. The worker passes the servers each bot's credential, and the gateway names the bot in every call (`_meta.bot`). Wiki.js's server keeps a bot's session until shortly before it ends. The eval env copies the stack's bot accounts into its database and runs the same bot step, so each session gets credentials of its own; `--swap` now runs a schedule's cases too.
    - **Found:** BookStack makes a token for any user and refuses it only on use, so the bootstrap checks the bot's roles first instead of leaving a dead token on every start. Wiki.js's `users.create` doesn't return the new user, which R15a's bot step read (dev had no Wiki.js `BOT_GROUPS` until now); it looks the account up. Wiki.js's sign-in limit answers "Too many requests", which the bootstrap didn't recognize; and five sign-ins a minute per address are fewer than a start's bots plus the admin, so the bootstrap keeps a bot's password without trying it, and sets a new one only for an account it just made or a bot with none. Wiki.js also has a minimum delay between one user's comments, as it had for the shared key before.
    - **Checked live:** `scripts/test-layer mcp-bookstack` and `mcp-wikijs` make two test bots with the platform's own code; a page and a comment written for a requester are the bot's, and a bot without the place's access is refused by the tool itself though the requester may ([EVALUATIONS](EVALUATIONS.md#platform-mcp-servers)). A BookStack bot without API access is told so and gets no token.
- **Goal:** agents run on a schedule: stale-review scans, stuck tickets, digests ([F41](FUTURE_WORK.md#f41-scheduled-work)), including a `standup-bot` that posts a team's digest to its channel (named in R5).
- **Decide first:** the principal of a run with no requester; which digests come first ([UC13](USE_CASES.md#uc13-scheduled-digests)); how a digest that cites a restricted source is posted (to a channel with that source's audience, as the month-end storyline does, or with the restricted-source note).
- **Fast check:** `scripts/check triggers connectors` (slots, the schedule file, a channel's post made once per run), then `scripts/test-layer mattermost -k schedule`.
- **Done when:** a scheduled scan posts its digest to a team channel once per slot, survives a restart without posting twice, and its writes stay inside the owning team's repos and projects (a canary).

### R16. Web console

- **Status:** done (2026-12-03), in two merges.
  - **Decided with the user on 2026-12-03** ([D41](ASSUMPTIONS.md#decided)):
    - **Platform admins only.** Anyone else who signs in is refused and shown nothing; people stay in chat, where their answers and approval cards are. Requester access is future work ([F46](FUTURE_WORK.md#f46-requesters-own-runs-in-the-console)), cheap later because every read goes through `rundata` with the reader. This changed the done-when below.
    - **Frontend:** server-rendered Jinja2 templates in the api role, one stylesheet, and a vendored, pinned htmx for partial reloads. No Node build.
    - **Sign-in through the chat tool:** Mattermost as an OAuth 2.0 provider, a part of the chat connector, so the core still names no chat tool (R10). The session is a signed cookie.
    - **No row-level security:** the console reads through `rundata` in the api process, so it isn't a second database client ([S16](ASSUMPTIONS.md#simplifications), [F26](FUTURE_WORK.md#f26-postgres-row-level-security)).
    - **Views:** runs, approvals as the run list's "waiting" filter with the pending calls on the run page, and read-only agents, connectors and policy. No cost dashboard, and no answering approvals in the console ([S13](ASSUMPTIONS.md#simplifications)).
    - Two steps, each merged once its checks and an independent review pass: R16a, sign-in and runs; R16b, agents, connectors and policy.
  - **R16a:** done. `COWORKERS_CONSOLE_URL` turns the console on at `/console`; `platform-init` makes its cookie key; the Mattermost connector's bootstrap turns on Mattermost's OAuth provider and keeps a trusted OAuth app, "Coworkers console", with the console's callback ([connector guide](connectors/mattermost.md)). The run list is metadata only and isn't logged; opening a run writes `run_viewed` with `via: console`, as `runs show` does with `via: cli` ([M13](ASSUMPTIONS.md#identity-and-policy)).
    - **Found:** Mattermost 11.5.0 refuses OAuth app management even to a system admin (`manage_oauth` was dropped from the role); 11.5.2 fixes it, so the dev image moved. A trusted app skips the consent screen on the server's `/oauth/authorize`, but Mattermost's web app may still show it when its own client-side route handles the redirect right after a Mattermost login. httpx keeps no cookie for a host without a dot, such as `localhost`, so the tests carry cookies by hand.
    - **Checked live:** `scripts/up` twice: the first start registered the app and stored its client, the second only read it. In a browser at `http://localhost:8090/console`, `sysadmin` signed in through Mattermost and saw every run, scheduled ones included; opening a scheduled run wrote `run_viewed` with `via: console`; `tobias.brandt` was refused. `scripts/test-layer mattermost -k console` signs in through the real OAuth flow and leaves no OAuth app behind.
    - **Review:** the independent review found an OAuth code in the api's access log (a code whose sign-in failed its state check stays valid until it expires), so a code, token or client secret in a URL's query is now redacted; and that the api kept the first sign-in it loaded, so an app the bootstrap registered again broke sign-in until a restart.
  - **R16b:** done. `/console/agents`: each agent on or off with the reason, its bot, model and tools per connector, resolved against the connectors that are set up as the api and the worker resolve them. `/console/connectors`: each connector's type, access, URLs, how people's accounts are found and its bots' accounts. `/console/policy`: the company's and each team's rules in order. The connectors' fields are picked by name (`console/inventory.py`), so no credential reaches a page ([D13](ASSUMPTIONS.md#decided)); a test renders every page with secrets set and finds none.
    - **Checked live:** as `sysadmin`, the three pages against the dev stack: every agent on, the four enabled connectors ready with their bots' accounts, Wiki.js off, and the company's and five teams' rules.
- **Goal:** runs, approvals, agents and connectors in a browser, for platform admins ([F13](FUTURE_WORK.md#f13-web-console)).
- **Decide first:** settled above.
- **Fast check:** `scripts/check console rundata chat connectors`, then `scripts/test-layer runs -k "console or rundata"` and `scripts/test-layer mattermost -k console`.
- **Done when:** a person who isn't a platform admin is refused (a canary), and a platform admin sees every run, with opening another person's run audit-logged.

### R19. Popular connectors

- **Goal:** connectors for popular tools, such as Slack (chat), Linear and Jira (tickets), and GitHub and GitLab (git), built with the connector kit ([R13](#r13-connector-kit-and-the-first-new-connector)). This is the first part of [F45](FUTURE_WORK.md#f45-hosted-connectors), hosted connectors.
- **Added on 2026-12-03 by the user, who makes its decisions before it's built.**
- **Split in two** (the user, 2026-12-03), so work starts before the tools and their accounts are set up:
  - **R19a, offline:** GitHub, then Linear, built from the vendors' docs and closed on the fast tier: stubbed HTTP, and every request checked against the vendor's published API description. Each merges on its own.
  - **R19a is done** (2026-12-03): GitHub ([github.md](connectors/github.md)) and Linear ([linear.md](connectors/linear.md)), each with its list of what R19b must check.
  - **R19b, live:** the same connectors against a test org and workspace: the layer checks, permission canaries and evals, and the fixes they bring.
  - **Slack** waits for its own decisions (below), then gets its own step.
- **Decided with the user** (2026-12-03):
  - How a connector acts as the requester ([D42](ASSUMPTIONS.md#decided)): GitHub and Linear are `checked`.
  - Our own MCP servers, not the vendors' ([D43](ASSUMPTIONS.md#decided)).
  - Bots are apps: a GitHub App per bot, and a Linear OAuth app per bot; the operator grants each its access in the tool ([D40](ASSUMPTIONS.md#decided)).
  - GitHub has no `approve_pr`; `merge_pr` stays ([D28](ASSUMPTIONS.md#decided)).
- **R19a's defaults** (decided while planning; changed only with the user):
  - GitHub finds a person's account by `ACCOUNTS` or `MATCH_BY=login`, since it hides emails; Linear by email ([D38](ASSUMPTIONS.md#decided)).
  - GitHub's server asks GitHub for the person's permission on a repo; Linear's ports Linear's team rule.
  - github.com by default; the API URL is a setting, so GitHub Enterprise Server may work, untested.
  - A run nobody asked for reads and writes with its bot's own app token, so the tool applies the app's access.
- **Still to decide** (the user):
  - Slack: beside Mattermost, which changes the "at most one chat connector" rule ([R10](#r10-chat-as-a-connector-type), [D30](ASSUMPTIONS.md#decided)), or in its place per deployment; either way it also needs the approval callback and the console's sign-in ([D41](ASSUMPTIONS.md#decided)).
  - Which tools come after GitHub, Linear and Slack (Jira, GitLab), and hosted, self-hosted or both where a tool has both.
  - R19b's test accounts and costs: a GitHub org and a Linear workspace for tests, and how they're seeded.
  - Whether R19 comes before the first public release ([R18](#r18-first-public-release)), as placed here, or after.
- **R19a's fast check:** `scripts/check mcp-github`, `scripts/check mcp-linear`, and `scripts/check connectors tool_gateway telemetry policy`. Their layer checks print `skip` until R19b.
- **R19a is done when:** each connector's server, connector module, agent blocks and policy grants pass the fast tier, its requests match the vendor's API description, and every assumption R19b must check is listed: as an `R19b:` comment where it's made (`grep -rn "R19b:" packages`), and in its setup guide's "Not yet checked live".
- **R19b is done when:** each connector's contract tests and permission canary pass against its test workspace, `scripts/eval --swap git=github` and `--swap tickets=linear` pass every suite's bar and canary, and every `R19b:` item is confirmed or fixed.

### R17. Model benchmarks and a second provider

- **Goal:** the models, prompts and tool descriptions agents use are chosen from measurements across Anthropic and OpenAI models.
- **Scope:** OpenAI entries in the model list, through the same Vercel gateway ([M28](ASSUMPTIONS.md#observability-and-quality)); a benchmark command that runs every eval suite several times per model and writes one table of quality, cost and latency from the audit log; tuning of instructions and tool descriptions, where each change answers a failure or waste seen in traces and stays only if the results hold.
- **Decide first:** which OpenAI models, runs per case and the budget (the old plan said 5 runs and $60; confirm).
- **Before the first long run:** check the per-machine model route ([D20](ASSUMPTIONS.md#decided)) uses the `COWORKERS_` prefix. A shell profile written before R2 may still export `FOO_ANTHROPIC_API_KEY` and `FOO_LLM_ROUTE`, which are ignored (the CLI and `scripts/eval` warn about them), so runs fall back to the default route, Vercel with the root `.env` key, or fail without one. Rename them to `COWORKERS_ANTHROPIC_API_KEY` and `COWORKERS_LLM_ROUTE`, then run one case to confirm the route and its cost before running every suite many times.
- **Done when:** the table covers the Anthropic entries and at least one OpenAI model on every suite; evals run end to end on an OpenAI model through the same checks; the chosen defaults and the table behind them are recorded in [M28](ASSUMPTIONS.md#observability-and-quality).

### R18. First public release

- **Goal:** others can install, use and contribute.
- **Scope:** CI extended to the layer checks (the module checks run from R6a); a contribution guide, a code of conduct and a security policy (`SECURITY.md`: how to report a vulnerability privately, which matters for a permissions and approvals platform); a changelog and versioning policy; a new demo recorded on the development seed; a license check of everything shipped (the copyright line in `LICENSE`, a `NOTICE` if needed, and the copied coding-agent skills: `phoenix-tracing` is under the Elastic License 2.0, the rest Apache-2.0 or MIT); a tagged version.
- **Done early (2026-12-10):** the new demo, generated from code in `demo/` rather than recorded, showing the target connector set ([D44](ASSUMPTIONS.md#decided)).
- **Decided early (2026-12-10):** publish the history rewritten in place, with `git filter-repo` removing from every commit the first seed's dumps and restore scripts, the original brief and starter files, the old demo's media and the data copied from the first seed (team files, scenario seeds). Clones from before the rewrite hold the old history: re-clone, never push from them.
- **Decide first:** the final name ([D36](ASSUMPTIONS.md#decided)) and where the repo is hosted.
- **Done when:** a fresh clone starts with one command, CI is green on the tagged commit, and the license check finds nothing unresolved.

## Risks to keep in view

- **Native tools per connector multiply the work per agent** (tool blocks and policy grants for every connector; eval cases no longer, [D31](ASSUMPTIONS.md#decided)).
- **Backdating PRs, tickets and wiki pages** rests on paths R6 chose but didn't try (`gitea restore-repo`, a `rails runner` script, SQL on BookStack's tables); R7 proves each in its step.
- **Cross-tool links** rest on planned IDs (creation order, slugs) and chat first; a tool that numbers differently than planned breaks them, so R7 checks every rendered link.
- **Authoring the seed is the largest piece of work.** Storylines first, background life last; R7's steps can run in parallel.
- **The shared stack:** R2 and R9 recreate it, so other sessions must be idle and rerun their tokens afterwards.

## Built before the repurpose

The first build's milestones, kept short so their links still land. What they built is described in [packages/platform/AGENTS.md](../packages/platform/AGENTS.md) and the MCP servers' `AGENTS.md` files.

### MS0. Project skeleton and fast checks

Done 2026-11-29: the uv workspace, the app image with API and worker roles, migrations, JSON logs and OpenTelemetry with redaction into Arize Phoenix, and `scripts/check`.

### MS1. Execution core

Done 2026-11-29: events with a duplicate check, the job queue, Pydantic AI's loop behind the gateways, run state saved at every step with resume after a crash or a wait, the audit log, run limits and the repeat check.

### MS2. Policy, identity and the tool gateway

Done 2026-11-29: principals and team lookup, layered default-deny policy, risk classes and approvals, the secrets store, acting as the requester, the audit view, and the Redmine MCP server.

### MS3. Mattermost and the first real conversation

Done 2026-11-29: one bot per agent, WebSocket intake, the thread as memory, reactions and progress, signed approval buttons, real models through Vercel AI Gateway or Anthropic, end-to-end tests and `scripts/verify`.

### MS4. Knowledge and the seed-data use cases

Done 2026-11-29: MCP servers for Gitea, BookStack and Mattermost, company-wide agents, the `helpdesk`, `deal-desk` and `triage` agents, the scenario seed, and evals with a real model (`scripts/eval`).

Of the later old milestones, MS5's remote MCP servers were built and are removed in [R3](#r3-remove-team-self-service); the rest of MS5 and MS10 (packaging the first build) are dropped; MS11 and MS12 became [R17](#r17-model-benchmarks-and-a-second-provider) and [R14](#r14-more-agent-skills); MS6 became [R15](#r15-scheduled-work); MS7 and MS8 stay future work ([F29](FUTURE_WORK.md#f29-delegation-and-a-front-door-bot), [F21](FUTURE_WORK.md#f21-coding-agent-backends)); MS9's setup form is dropped with team self-service, and its gates were built.
