# Decision: traces are viewed in Arize Phoenix

- **Status:** decided on 2026-11-28. Answers [AQ15](../ARCHITECTURE.md#open-design-questions).
- **Recorded in:** [M25](../ASSUMPTIONS.md#observability-and-quality) and [M30](../ASSUMPTIONS.md#delivery).
- **Confidence:** high. The UI can be swapped by configuration, because the spans are plain OpenTelemetry.

## Decision

- **Traces are OpenTelemetry spans** from Pydantic AI ([agent-loop.md](agent-loop.md)), redacted before export ([D13](../ASSUMPTIONS.md#decided)).
- **Arize Phoenix shows them,** as one container in the Compose stack.

## Options compared

On 2026-11-28:

| Option | For | Against |
|---|---|---|
| **Arize Phoenix** | Since 15.10 it reads OpenTelemetry LLM spans directly. It shows each run as a tree of agent, model and tool steps, with messages, tool calls and token counts. It has logins and API keys | Elastic License 2.0: free to self-host, but not to offer as a hosted service |
| Jaeger | Apache-2.0, a CNCF project | Shows LLM data only as raw span attributes; its LLM view is still a preview |
| Pydantic Logfire | Made by the Pydantic AI team | Hosted, or self-hosted only on the Enterprise plan and Kubernetes; this environment is offline |

## What was tested

On Phoenix 22.0.1, with a scripted model and the spike scripts in [research/pydantic-ai-loop/](../research/pydantic-ai-loop/README.md):
- A run showed as a tree of agent, model and tool steps, with messages, tool calls and token counts.
- A redacted secret stayed redacted.
- **One extra library is needed.** With plain OpenTelemetry export, Phoenix didn't show model replies or tool-result messages. Arize's span processor for Pydantic AI (`openinference-instrumentation-pydantic-ai`) fills both in.

## Settings for this environment

Set up at [MS0](../MILESTONES.md#ms0-project-skeleton-and-fast-checks):
- **Login stays on,** which is Phoenix's default in Docker (`PHOENIX_ENABLE_AUTH`). Both secrets are set too; how they're made is [not designed](#not-designed) yet. Sending spans then needs an API key, which the bootstrap gives the app ([M41](../ASSUMPTIONS.md#delivery)).
- **Phoenix's own usage telemetry and its built-in assistant are off** (`PHOENIX_TELEMETRY_ENABLED=false`, `PHOENIX_DISABLE_AGENT_ASSISTANT=true`). Both are on by default.
- **Phoenix keeps its data in Postgres, in a schema of its own (`phoenix`) inside the platform's database** (decided 2026-11-28; `PHOENIX_SQL_DATABASE_URL` and `PHOENIX_SQL_DATABASE_SCHEMA`).
  - **Why Postgres:** Phoenix's docs put SQLite at local, single-user use and recommend Postgres for concurrent access. Here several sessions and eval runs write traces while people and coding agents query them.
  - **Why a schema:** it keeps Phoenix's tables and migrations apart from the platform's.
  - **Its own role:** the one-shot service that creates the platform's database ([M30](../ASSUMPTIONS.md#delivery)) also creates the schema and a role that owns only it. The platform's role gets no access, because traces can hold restricted content ([M25](../ASSUMPTIONS.md#observability-and-quality)).
  - *Alternatives:* its own SQLite volume, which is the default; a separate database, which separates just as well, but could never be queried together with run data. No role reads both in this build; a read-only one for analysis can be added later.
  - *Not run yet:* Phoenix on Postgres 16 with a schema set. Its docs give 14 as the minimum; MS0 exercises it.

## Not designed

- Deferred to [F31](../FUTURE_WORK.md#f31-trace-access-by-reader): how trace access by reader maps onto Phoenix's users and projects. Only platform admins open Phoenix in this build.
- How `PHOENIX_SECRET` and `PHOENIX_ADMIN_SECRET` are made. The plan, to settle at [MS0](../MILESTONES.md#ms0-project-skeleton-and-fast-checks):
  - **The stack generates them, not a person.** A one-shot service writes random values (`openssl rand -hex 32`) to a named volume if they're missing, and never prints them ([D13](../ASSUMPTIONS.md#decided)). Phoenix starts after it (`service_completed_successfully`). The bootstrap reads the admin secret there to create the app's API key, and keeps that key in the same volume so a restart reuses it ([M41](../ASSUMPTIONS.md#delivery)).
  - **Why set both:** since Phoenix 21 `PHOENIX_SECRET` is optional, but the admin secret needs it, and without it a copy of Phoenix's database can decrypt the credentials saved there.
  - **Why not a `.env`:** the stack is shared, but each worktree has its own copy of `.env`. The copies drift, and starting the stack from one with another value changes the secret, which invalidates Phoenix's API keys. In a volume, `down -v` resets the secrets together with Phoenix's data. The two are in different volumes, so always reset them together.
  - **Departs from Phoenix's advice, on purpose for a local build:** the admin secret stays set after the app's key exists, and `PHOENIX_SECRET` sits in a plain volume.
  - **To check:** Phoenix reads them only from environment variables (its docs show no file option), so a wrapper has to load them from the volume. The default image may have no shell (a separate `-debug` variant exists), so the wrapper may have to be Python.
- How a person signs in to the UI. Neither secret is a UI password. The plan, to settle at [MS0](../MILESTONES.md#ms0-project-skeleton-and-fast-checks):
  - **The stack presets a known dev password** for Phoenix's built-in admin (`admin@localhost`) with `PHOENIX_DEFAULT_ADMIN_INITIAL_PASSWORD`, the same way the four systems have fixed admin logins.
  - **Why not the default `admin`:** since Phoenix 21 it must be changed before the first session opens. The new password then lives only in Phoenix's database, so a reset brings back `admin` and the forced change, against [D18](../ASSUMPTIONS.md#decided).
  - **[README.md](../../README.md#systems-and-logins) gets a Phoenix row** in the same change that adds the service, not earlier.
  - **To check:** that a preset password skips the forced change. Phoenix's docs don't say.

## When to revisit

- **Trace access by reader can't be built on Phoenix's users and projects:** put the platform in front of it, or move to another backend.
- **The platform is offered to others as a hosted service:** the licence doesn't allow Phoenix there.
