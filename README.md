# Foo Corp agent platform

A platform for "agentic coworkers" that any team at Foo Corp can set up and use. Teams create agents and reach them in Mattermost; agents work across Gitea, Redmine and BookStack, only ever with the permissions of the person who asked. The task is in [TAKEHOME_TASK.md](TAKEHOME_TASK.md).

## Status

| Part | State |
|---|---|
| Foo Corp's internal systems, with seed data | Works: see [Install](#install) |
| Design: decisions, assumptions, open questions | In progress: [docs/](docs/) |
| The platform | Not built yet: next is [MS0](docs/MILESTONES.md#ms0-project-skeleton-and-fast-checks) |

## What the platform will do

- **Meet people where they work:** mention an agent or DM it in Mattermost, or ask a front-door bot that routes to the right team's agent. Agents can also start from Gitea and Redmine (assign a ticket, ask for a review) or on a schedule.
- **Respect permissions:** an agent only sees and does what the person who asked could do themselves.
- **Ask only when it matters:** reads and easy-to-undo actions just happen; risky or hard-to-undo ones ask for approval in the conversation.
- **Show progress and leave a trail:** reactions and a progress message show what's happening, and every action is audited, traced and costed.
- **Survive failures:** runs resume after a crash from their last saved step, without repeating writes that already finished.
- **Hand off coding work:** an agent can pass a coding task to an external coding agent that opens a draft PR (a stub in this build).

```mermaid
flowchart LR
    P[People in Mattermost] --> PL[Platform]
    E[Gitea and Redmine events, schedules] --> PL
    PL -->|policy check, approval if needed| T[Tools: Gitea, Redmine, BookStack, Mattermost]
    PL --> J[(Postgres: run state and audit log)]
```

## Install

Needs Docker with Compose and about 2 GB of free memory. On Apple Silicon, Mattermost runs under amd64 emulation ([docker-compose.override.yml](docker-compose.override.yml)), so Docker's x86/amd64 emulation must be available.

Unzip the submission (or clone the repo), then from its folder:

```sh
docker compose -p takehome up -d --wait
```

The first start restores everything from `seed/` (under a minute). Once the platform is built, the same start will also set up its default agents in Gitea, so nothing needs configuring by hand. Installing the platform itself will be added here then.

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

Every employee has an account, e.g. `lee.kowalski` / `Foo-User-2026!` (BookStack uses the email, `lee.kowalski@foo.example`).

## Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): the platform design (draft), with diagrams.
- [docs/MILESTONES.md](docs/MILESTONES.md): the order the platform is built in.
- [docs/USE_CASES.md](docs/USE_CASES.md): what Foo's people ask for in Mattermost, and which of it agents handle first.
- [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md): decisions, assumptions with confidence levels, simplifications and open questions.
- [docs/FUTURE_WORK.md](docs/FUTURE_WORK.md): features cut for now, and how each fits later.
- [AGENTS.md](AGENTS.md): instructions for coding agents working on this repo.
