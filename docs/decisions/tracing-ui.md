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
- **Login stays on,** which is Phoenix's default in Docker (`PHOENIX_ENABLE_AUTH`). Both secrets are set too ([how](#secrets-and-sign-in)). Sending spans then needs an API key, which the bootstrap gives the app ([M41](../ASSUMPTIONS.md#delivery)).
- **Phoenix's own usage telemetry and its built-in assistant are off** (`PHOENIX_TELEMETRY_ENABLED=false`, `PHOENIX_DISABLE_AGENT_ASSISTANT=true`). Both are on by default.
- **Phoenix keeps its data in Postgres, in a schema of its own (`phoenix`) inside the platform's database** (decided 2026-11-28; `PHOENIX_SQL_DATABASE_URL` and `PHOENIX_SQL_DATABASE_SCHEMA`).
  - **Why Postgres:** Phoenix's docs put SQLite at local, single-user use and recommend Postgres for concurrent access. Here several sessions and eval runs write traces while people and coding agents query them.
  - **Why a schema:** it keeps Phoenix's tables and migrations apart from the platform's.
  - **Its own role:** the one-shot service that creates the platform's database ([M30](../ASSUMPTIONS.md#delivery)) also creates the schema and a role that owns only it. The platform's role gets no access, because traces can hold restricted content ([M25](../ASSUMPTIONS.md#observability-and-quality)).
  - *Alternatives:* its own SQLite volume, which is the default; a separate database, which separates just as well, but could never be queried together with run data. No role reads both in this build; a read-only one for analysis can be added later.
  - Phoenix on Postgres 16 with a schema set ran at MS0; see [Secrets and sign-in](#secrets-and-sign-in) for the one grant it needs.

## Secrets and sign-in

Settled at [MS0](../MILESTONES.md#ms0-project-skeleton-and-fast-checks) (2026-11-29) and tested live. Services and volumes: [ARCHITECTURE.md](../ARCHITECTURE.md#deployment).
- **The stack generates both secrets, not a person.** The one-shot `platform-init` writes random values to the `phoenix-secrets` volume if they're missing, and never prints them ([D13](../ASSUMPTIONS.md#decided)). The admin secret gets an `a1` prefix, because Phoenix wants a digit and a lowercase letter in it. Phoenix starts after `platform-init` (`service_completed_successfully`).
  - **Why set both:** since Phoenix 21 `PHOENIX_SECRET` is optional, but the admin secret needs it, and without it a copy of Phoenix's database can decrypt the credentials saved there.
  - **Why not a `.env`:** the stack is shared, but each worktree has its own copy of `.env`. The copies drift, and starting the stack from one with another value changes the secret, which invalidates Phoenix's API keys. In a volume, `down -v` resets the secrets together with Phoenix's data. The two are in different volumes, so always reset them together.
- **Phoenix reads them only from environment variables,** and its image has no shell. Its Compose entrypoint is a Python one-liner that loads both from the volume and execs Phoenix.
- **The app gets a system API key, never the admin secret.** The bootstrap (the app image in a one-shot role, [M41](../ASSUMPTIONS.md#delivery)) mounts the admin secret read-only and creates the key with `POST /v1/system/api_keys`. It keeps the key in the `platform-secrets` volume, which the api and worker mount read-only. On each start it checks the key and replaces one Phoenix rejects.
- **Sign-in uses a preset dev password,** `admin@localhost` / `Foo-Admin-2026!`, set with `PHOENIX_DEFAULT_ADMIN_INITIAL_PASSWORD` ([README.md](../../README.md#systems-and-logins)).
  - **Phoenix still forces a change at first sign-in.** That holds for a preset password and for users an admin creates with a password; both were tried. Its form refuses the same password, but the server's `patchViewer` mutation accepts it.
  - **So the bootstrap signs in as the admin and re-sets the same password** while a change is pending. A reset then brings back the documented login with no forced step ([D18](../ASSUMPTIONS.md#decided)). Best effort: if it fails, people get Phoenix's form.
  - **Why not the default `admin`:** since Phoenix 21 it must be changed before the first session opens, and the new password would live only in Phoenix's database.
- **Departs from Phoenix's advice, on purpose for a local build:** the admin secret stays set after the app's key exists, and both secrets sit in a plain volume.
- **Postgres 16 with a schema works** (tested at MS0). Phoenix's role needs `CREATE` on the database, because Phoenix runs `CREATE SCHEMA IF NOT EXISTS`, which Postgres checks even when the schema exists.
- **Also off in the stack:** public-internet requests (`PHOENIX_ALLOW_EXTERNAL_RESOURCES=false`; the environment is offline) and code mode in Phoenix's MCP server (`PHOENIX_ENABLE_MCP_CODE_MODE=false`, [D14](../ASSUMPTIONS.md#decided)).

## Not designed

- Deferred to [F31](../FUTURE_WORK.md#f31-trace-access-by-reader): how trace access by reader maps onto Phoenix's users and projects. Only platform admins open Phoenix in this build. Coding agents read traces through a viewer account ([.agents/AGENTS.md](../../.agents/AGENTS.md#installed)).

## When to revisit

- **Trace access by reader can't be built on Phoenix's users and projects:** put the platform in front of it, or move to another backend.
- **The platform is offered to others as a hosted service:** the licence doesn't allow Phoenix there.
