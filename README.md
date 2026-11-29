# Foo Corp agent platform

A platform for "agentic coworkers" that any team at Foo Corp can set up and use. Teams create agents and reach them in Mattermost; agents work across Gitea, Redmine and BookStack, only ever with the permissions of the person who asked. The task is in [TAKEHOME_TASK.md](TAKEHOME_TASK.md).

## Status

| Part | State |
|---|---|
| Foo Corp's internal systems, with seed data | Works: see [Install](#install) |
| Design: decisions, assumptions, open questions | In progress: [docs/](docs/) |
| The platform | The app, its database and Arize Phoenix start with the stack, with fast checks and redacted logs and traces ([MS0](docs/MILESTONES.md#ms0-project-skeleton-and-fast-checks)). Its execution core is built and tested with fakes: runs that resume after a crash or a wait, a job queue, an audit log and run limits ([MS1](docs/MILESTONES.md#ms1-execution-core)). Every tool call is checked by layered policy, runs as the person who asked, and isn't repeated; hard-to-undo writes wait for their approval. The first real tools work against Redmine ([MS2](docs/MILESTONES.md#ms2-policy-identity-and-the-tool-gateway)). People ask an agent in Mattermost and a real model answers in the thread; approvals are buttons in the conversation ([MS3](docs/MILESTONES.md#ms3-mattermost-and-the-first-real-conversation)). Agents work across all four systems: a company-wide `@helpdesk`, `@deal-desk` and `@gateway-triage`, on a scenario seed with evals they pass ([MS4](docs/MILESTONES.md#ms4-knowledge-and-the-seed-data-use-cases)). Next: configuration as code and scheduled work |

## What the platform will do

- **Meet people where they work:** mention an agent or DM it in Mattermost. Agents can also run on a schedule, for example to chase stale PR reviews.
- **Respect permissions:** an agent only sees and does what the person who asked could do themselves.
- **Ask only when it matters:** reads and easy-to-undo actions just happen; risky or hard-to-undo ones ask for approval in the conversation.
- **Show progress and leave a trail:** reactions and a progress message show what's happening, and every action is audited, traced and costed.
- **Survive failures:** runs resume after a crash from their last saved step, without repeating writes that already finished.

```mermaid
flowchart LR
    P[People in Mattermost] --> PL[Platform]
    E[Schedules] --> PL
    PL -->|policy check, approval if needed| T[Tools: Gitea, Redmine, BookStack, Mattermost]
    PL --> J[(Postgres: run state and audit log)]
```

## Install

Needs Docker with Compose and about 2 GB of free memory. On Apple Silicon, Mattermost runs under amd64 emulation ([docker-compose.override.yml](docker-compose.override.yml)), so Docker's x86/amd64 emulation must be available.

Unzip the submission (or clone the repo), then from its folder:

```sh
docker compose -p takehome up -d --wait
```

Agents need an LLM key ([D20](docs/ASSUMPTIONS.md#decided)). Put a Vercel AI Gateway key in a `.env` file next to `docker-compose.yml` (`AI_GATEWAY_API_KEY=…`), or, with only an Anthropic key, set `FOO_LLM_ROUTE=anthropic` and `FOO_ANTHROPIC_API_KEY=…` there or in your shell. Without one, everything starts, and agents reply that no model is configured.

The first start restores everything from `seed/` (under a minute), builds the platform's image and starts it beside the four systems: its database, generated secrets, Arize Phoenix for traces, the app, and a Mattermost bot for each default agent. Nothing needs configuring by hand.

To reset everything to the seed data:

```sh
docker compose -p takehome down -v
```

## Systems and logins

All systems run locally, seeded with Foo Corp's people, teams and history.

| System | URL | Admin login |
|---|---|---|
| Mattermost (chat) | http://localhost:8065 | `admin` / `Foo-Admin-2026!` |
| Gitea (code) | http://localhost:3000 | `foo-admin` / `Foo-Admin-2026!` |
| BookStack (wiki) | http://localhost:6875 | `admin@foo.example` / `Foo-Admin-2026!` |
| Redmine (tickets) | http://localhost:3080 | `admin` / `Foo-Admin-2026!` |
| Arize Phoenix (the platform's traces) | http://localhost:6006 | `admin@localhost` / `Foo-Admin-2026!` |
| Platform API | http://localhost:8090/healthz | none; health, and the callback Mattermost's approval buttons use |

Every employee has an account, e.g. `lee.kowalski` / `Foo-User-2026!` (BookStack uses the email, `lee.kowalski@foo.example`).

## Try it

Sign in to Mattermost as an employee in the API Gateway team, for example `lena.rossi` / `Foo-User-2026!`, open the `Team Eng Api Gateway` channel and ask the team's agent, `@gateway-triage`:

- *@gateway-triage are there open tickets in the IT project about VPN?* It reacts 👀, searches Redmine as Lena, and answers in the thread with links; follow-ups in the thread keep the context.
- *@gateway-triage close ticket #N* for one of her tickets: closing is hard to undo, so it asks first with Approve and Decline buttons that only Lena can use.
- Ask about a ticket in a private project: the answer stays in the thread and ends with a note that its source is restricted; whoever asks is responsible for where they ask ([D27](docs/ASSUMPTIONS.md#decided)).
- DM the bot directly, or add it to another channel to use it there; removing it from a channel turns it off there.

The scenario seed ([scenario-seed/](scenario-seed/README.md)) adds threads to try the other agents in, for example as `ada.tanaka`:

- In `~ask-finance`, reply to her conference-ticket question with *@helpdesk can you answer this?*: the rule from the Expense Policy, quoted and linked. *@helpdesk please file this* in her invoice thread files a Finance Requests ticket as her.
- In `~eng-all`, as `alex.bianchi`, reply *@helpdesk can you check?* to "Who owns webhooks?": the owner from the repo's CODEOWNERS, and the stale catalog row named.
- In `~deal-desk`, as a rep, ask *@deal-desk who signs off?* on a deal thread: the approvals from the Contract Playbook.
- In `~eng-all`, as `alex.bianchi`, reply *@helpdesk is it?* to the question about the sessions runbook: it's stale (reviewed in 2024, and dc1 is gone), with its owner from CODEOWNERS and an offer to file a ticket.

Every step is in the run's audit log, which the requester and platform admins can read (`docker compose -p takehome exec -T platform-api foo-platform runs show <run> --as lena.rossi`; run IDs are in the worker's logs), and in its trace in Phoenix.

## Develop

Needs [uv](https://docs.astral.sh/uv/) and Node. The platform is Python 3.14 in a uv workspace ([packages/platform/](packages/platform/AGENTS.md)).

```sh
scripts/setup-git-hooks        # once per clone: fast checks on staged files before each commit
scripts/check                  # all module checks: lint, format, types, import layers, tests, docs (seconds)
scripts/check telemetry        # one module
scripts/test-layer db          # a layer against the running stack
scripts/test-layer runs        # the database-backed tests, crash and resume included (starts db-port)
scripts/test-layer mattermost  # end to end against the real Mattermost and Redmine, with a scripted model
scripts/test-layer model       # the real model through each route (paid, cents)
scripts/verify                 # all of the above, before merging (--live adds the paid model check)
```

## Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): the platform design (draft), with diagrams.
- [docs/MILESTONES.md](docs/MILESTONES.md): the order the platform is built in.
- [docs/USE_CASES.md](docs/USE_CASES.md): what Foo's people ask for in Mattermost, and which of it agents handle first.
- [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md): decisions, assumptions with confidence levels, simplifications and open questions.
- [docs/FUTURE_WORK.md](docs/FUTURE_WORK.md): features cut for now, and how each fits later.
- [AGENTS.md](AGENTS.md): instructions for coding agents working on this repo.
