# AGENTS.md

A platform for "agentic coworkers" that any team at Foo Corp can set up and use. People reach agents in Mattermost; agents work across Gitea, Redmine and BookStack, act within the requester's permissions, and ask for approval before risky actions. It's a take-home assessment ([TAKEHOME_TASK.md](TAKEHOME_TASK.md)) built as a production-grade design with a thin working slice.

## Status

- **Phase:** design. No platform code exists yet.
- **Open questions** that would change scope: [docs/ASSUMPTIONS.md#open-questions](docs/ASSUMPTIONS.md#open-questions). Until they're answered, the defaults listed there apply.
- **Not designed yet:** detailed architecture, data model, module layout, language and framework.

## Docs map

Read a doc when the task needs it, not up front.

| Doc | What it holds |
|---|---|
| [TAKEHOME_TASK.md](TAKEHOME_TASK.md) | The original task statement. Don't edit. |
| [README.md](README.md) | The provided environment: systems, URLs, logins, start and reset. Don't edit. |
| [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md) | Decisions, assumptions with confidence levels, simplifications, open questions. IDs: `D`, `H`, `M`, `L`, `S`, `Q`. |
| [docs/FUTURE_WORK.md](docs/FUTURE_WORK.md) | Features cut for now, and how each fits later. IDs: `F`. |
| `docs/ARCHITECTURE.md` | *Not written yet.* The system design, once it's settled. |
| `docs/decisions/` | *Not created yet.* One file per decision that needs more than a few lines. |
| Nested `AGENTS.md` | *None yet.* Details for one part of the system, next to its code. |

## Environment

Mattermost, Gitea, BookStack and Redmine, seeded with Foo Corp's people, teams and history. Details and logins are in [README.md](README.md).

```sh
docker compose -p takehome up -d --wait   # start (first run restores seed/)
docker compose -p takehome down -v        # reset
```

## Tech stack

- **Decided:** Docker Compose, Postgres 16 for state, queue and journal ([S2](docs/ASSUMPTIONS.md#simplifications)), MCP for all tools ([M4](docs/ASSUMPTIONS.md#composition)), OpenTelemetry traces in Jaeger or Phoenix ([M25](docs/ASSUMPTIONS.md#observability-and-quality)).
- **Not decided:** language (TypeScript or Python) and agent framework ([M32](docs/ASSUMPTIONS.md#delivery)); LLM provider ([Q2](docs/ASSUMPTIONS.md#q2-llm-provider-and-data-policy)).

## Architecture

High level only; see [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md) for each part. One app with separate modules ([S1](docs/ASSUMPTIONS.md#simplifications)):

- **Triggers:** Mattermost mentions, DMs and commands, schedules, Gitea and Redmine webhooks, all turned into one event format ([M19](docs/ASSUMPTIONS.md#triggers)).
- **Management:** agent specs, policies and skills, stored in a Gitea config repo ([S7](docs/ASSUMPTIONS.md#simplifications)).
- **Execution:** durable runs from an append-only journal in Postgres ([M14](docs/ASSUMPTIONS.md#execution)).
- **Policy:** default-deny YAML rules in layers; effective permissions are the overlap of agent, requester and team ([M8](docs/ASSUMPTIONS.md#identity-and-policy), [M9](docs/ASSUMPTIONS.md#identity-and-policy)).
- **Tool gateway:** every tool call goes through it; it checks policy, adds credentials, and writes idempotently ([M4](docs/ASSUMPTIONS.md#composition), [M15](docs/ASSUMPTIONS.md#execution)).
- **Model gateway:** every model call goes through it ([M28](docs/ASSUMPTIONS.md#observability-and-quality)).

## Rules that must hold

Each has its reason in [docs/ASSUMPTIONS.md](docs/ASSUMPTIONS.md). Ask before breaking one.

- An agent never gives a user access to anything they couldn't reach directly ([D4](docs/ASSUMPTIONS.md#decided)).
- Every tool call goes through the tool gateway and the policy check; every step is written to the journal.
- Writes with side effects are idempotent ([M15](docs/ASSUMPTIONS.md#execution)). Agents never merge PRs.
- Secrets never reach prompts, logs or traces ([D13](docs/ASSUMPTIONS.md#decided), [M12](docs/ASSUMPTIONS.md#identity-and-policy)).
- No code execution in this build ([D14](docs/ASSUMPTIONS.md#decided)). No Mattermost Agents plugin ([D15](docs/ASSUMPTIONS.md#decided)).
- An interface only where a second implementation exists now ([M3](docs/ASSUMPTIONS.md#composition)).

## Verification

Commands are *not defined yet*. The plan is three tiers ([M36](docs/ASSUMPTIONS.md#verification)):

- **While iterating:** run only the checks for the module or layer you changed. They should take seconds.
- **When the work is done, or in PR checks:** run the full gates (end-to-end, permission canaries, crash and resume).
- **Before merging spec or prompt changes, and before a release:** run the evals with a real model.

## Working on this repo

- **Keep docs current in the same change** as the code or decision they describe.
- **Put details next to what they describe.** Each part of the system gets its own `AGENTS.md`. Keep this file high level.
- **Keep the setup agent-neutral:**
  - Use `AGENTS.md`, never `CLAUDE.md`. When both exist, Claude Code reads only `CLAUDE.md`, so a `CLAUDE.md` would hide these instructions from it.
  - Where a tool only reads its own path (for example Claude Code's `.claude/skills/`), keep one shared copy and symlink the tool's path to it. Edit the real files, not the symlink.
  - Where a symlink isn't practical, for example MCP configs that differ in format per tool, duplicate the config and keep the copies in sync.
- **Record decisions with their reasons,** the alternatives considered, and a confidence level (Decided, High, Medium, Low). Future sessions need the why, not just the what.
- **Mark what isn't designed or built yet,** and keep open questions listed until they're answered.
- **Decide implementation details when they're needed,** not up front.
- **Refer to decisions by ID** (`D4`, `M15`, `F21`) and keep IDs stable. When an item changes, update the places that refer to it.
- **Be brief.** Bullets over prose, no repetition across docs: link instead.
- **Use Mermaid diagrams** where they show important context about how parts of the system work together, such as flows, sequences or state. Skip them where a short list says the same.
- **Ask the user** before changing a Decided item or anything that changes scope.
