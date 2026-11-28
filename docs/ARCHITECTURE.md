# Architecture

**Draft.** The overall shape is decided; most internals aren't designed yet. Reasons and confidence levels for each choice are in [ASSUMPTIONS.md](ASSUMPTIONS.md), and the build order is in [MILESTONES.md](MILESTONES.md). "Agent" means a platform agent.

Each section is marked:
- **Decided:** settled; change only with a recorded decision.
- **Outline:** the shape is agreed, details are open.
- **Not designed:** placeholder.

Open design questions have IDs `AQ1`… and are listed [at the end](#open-design-questions).

## Context

**Decided.** The platform runs beside Foo's four systems and acts in them on behalf of people.

```mermaid
flowchart LR
    U["Foo employees"] -->|"mention, DM, slash command"| MM["Mattermost"]
    MM <-->|"REST and WebSocket"| P["Agent platform"]
    G["Gitea"] -->|"webhooks, config repo"| P
    R["Redmine"] -->|"webhooks"| P
    P -->|"tools, as the requester"| G
    P -->|"tools, as the requester"| R
    P -->|"tools"| B["BookStack"]
    P -->|"model calls"| L["LLM provider"]
    P -->|"coding tasks"| C["Coding-agent backend (stub)"]
    P -->|"redacted traces"| T["Arize Phoenix"]
    PT["Platform team and team leads"] -->|"specs, policies, skills as PRs"| G
```

## Components

**Outline.** One app image with an API role and a worker role ([S1](ASSUMPTIONS.md#simplifications)), plus Postgres.

```mermaid
flowchart TB
    subgraph APP["Platform app"]
        CH["Chat adapter (Mattermost)"]
        TR["Trigger adapters: webhooks, scheduler"]
        EV["Events and jobs"]
        EX["Execution: workers, agent loop"]
        MGMT["Management: specs, policies, skills"]
        PO["Policy"]
        TG["Tool gateway"]
        MG["Model gateway"]
        OT["Telemetry with redaction"]
    end
    CH --> EV
    TR --> EV
    EV --> EX
    MGMT --> EX
    MGMT --> PO
    EX -->|"progress, approvals, replies"| CH
    EX --> MG
    EX --> TG
    TG -->|"allow, deny or needs approval"| PO
    TG --> MCP["MCP servers: Gitea, Redmine, BookStack, Mattermost, coding-agent"]
    MG --> LLM["LLM provider or scripted fake"]
    EX --> DB[("Postgres: events, jobs, run state, audit log, notes, secrets")]
    EV --> DB
    EX -.-> OT
```

| Component | Does | Status | Refs |
|---|---|---|---|
| Chat adapter | Mattermost intake, reactions, progress, approval cards, replies, audience check | Outline | [H1](ASSUMPTIONS.md#high-confidence), [M23](ASSUMPTIONS.md#guardrails), [M35](ASSUMPTIONS.md#triggers) |
| Trigger adapters | Gitea and Redmine webhooks, schedules | Outline | [M19](ASSUMPTIONS.md#triggers) |
| Events and jobs | One event format, duplicate check, per-team queue | Outline | [S2](ASSUMPTIONS.md#simplifications), [M18](ASSUMPTIONS.md#execution) |
| Execution | Pydantic AI's agent loop, runs that resume, waits, budgets | Outline | [M14](ASSUMPTIONS.md#execution), [M17](ASSUMPTIONS.md#execution), [M32](ASSUMPTIONS.md#delivery) |
| Management | Loads versioned specs, policies and skills from the config repo | Outline | [M2](ASSUMPTIONS.md#composition), [S7](ASSUMPTIONS.md#simplifications) |
| Policy | Default-deny layered rules, risk classes, approval decisions | Outline | [M9](ASSUMPTIONS.md#identity-and-policy), [M10](ASSUMPTIONS.md#identity-and-policy) |
| Tool gateway | Policy check, credentials, acting as the user, no repeated writes | Outline | [M4](ASSUMPTIONS.md#composition), [M15](ASSUMPTIONS.md#execution), [S4](ASSUMPTIONS.md#simplifications) |
| Model gateway | Provider access through Pydantic AI, routing, keys, token accounting | Outline | [M28](ASSUMPTIONS.md#observability-and-quality) |
| Telemetry | OpenTelemetry spans and JSON logs, redacted before export | Decided | [D13](ASSUMPTIONS.md#decided), [M25](ASSUMPTIONS.md#observability-and-quality) |

The front-door bot isn't a component: it's a platform agent whose only tool is a handoff ([M34](ASSUMPTIONS.md#triggers)).

## Request lifecycle

**Outline.** A mention in a thread, end to end. Every step is written to the audit log ([S3](ASSUMPTIONS.md#simplifications)).

```mermaid
sequenceDiagram
    actor U as Requester
    participant MM as Mattermost
    participant CA as Chat adapter
    participant EX as Execution
    participant MG as Model gateway
    participant TG as Tool gateway
    participant S as Gitea, Redmine or BookStack
    U->>MM: mentions an agent in a thread
    MM->>CA: post event over WebSocket
    CA->>MM: eyes reaction
    CA->>EX: event, deduplicated and queued as a run
    loop until done or out of budget
        EX->>MG: model call with the thread as context
        MG-->>EX: answer or tool call
        EX->>TG: tool call
        TG->>TG: policy check for agent, requester, team and risk
        opt needs approval
            TG-->>EX: needs approval
            EX->>CA: approval card, hourglass reaction
            U->>MM: approves
            MM->>CA: button action
            CA->>EX: approval event, run resumes
        end
        TG->>S: call as the requester, unless this write already finished
        S-->>TG: result
        TG-->>EX: result, marked untrusted
    end
    EX->>CA: reply after the audience check
    CA->>MM: reply in thread, check mark reaction
```

## Execution model

**Outline.** [M14](ASSUMPTIONS.md#execution), [M15](ASSUMPTIONS.md#execution), [M17](ASSUMPTIONS.md#execution), [M32](ASSUMPTIONS.md#delivery), [S3](ASSUMPTIONS.md#simplifications).
- **Decided:** Pydantic AI's `Agent` runs the loop ([decision](decisions/agent-loop.md)). One generic loop runs every agent from its spec ([S6](ASSUMPTIONS.md#simplifications)).
- An event becomes a job; a worker claims it and starts or continues a run.
- The platform's checks are Pydantic AI capabilities around each model call and tool call: policy, audit entry, repeat check, redaction and budget. Policy is the outermost one.
- A run's state is its conversation, saved after every settled step. After a crash the run continues from the last saved state, and the step that was in flight runs again.
- A wait saves the state and ends the run in memory. The answer queues the run again. Each continuation is a new Pydantic AI run on the same conversation, so one platform run can span several.

```mermaid
stateDiagram-v2
    [*] --> Queued: event accepted
    Queued --> Running: worker claims the job
    Running --> Running: step finished, state saved
    Running --> Waiting: needs an approval or an external job
    Waiting --> Queued: answer arrives
    Running --> Queued: worker crashed, job claimed again
    Running --> Done: reply posted
    Running --> Failed: out of budget, or an error that can't be retried
    Done --> [*]
    Failed --> [*]
```

- **Not designed:** the run-state and audit tables, and how state is saved at each step ([AQ3](#open-design-questions)); retry and timeout values.

## Identity, permissions and policy

**Outline.** [D4](ASSUMPTIONS.md#decided), [M8](ASSUMPTIONS.md#identity-and-policy)–[M13](ASSUMPTIONS.md#identity-and-policy), [S4](ASSUMPTIONS.md#simplifications).
- Every run carries a principal: requester, agent and team. Event runs use the agent's owning team.
- Effective permissions are the overlap of agent grants, the requester's access and team policy.
- **Not designed:** policy rule format ([AQ6](#open-design-questions)), team lookup sources ([AQ7](#open-design-questions)).

## Data and storage

**Not designed.** Postgres holds events, jobs, run state, the audit log, notes, the config cache and secrets ([M30](ASSUMPTIONS.md#delivery)). Every row carries a team, with row-level security from the first table ([M13](ASSUMPTIONS.md#identity-and-policy)).

## Platform-agent configuration

**Outline.** Versioned specs, policies and skills per team in the Gitea config repo, reloaded on merge ([M2](ASSUMPTIONS.md#composition), [M5](ASSUMPTIONS.md#composition), [S7](ASSUMPTIONS.md#simplifications)). The loader reads a directory, so local files work before the config repo exists.
- **Decided:** the defaults live in `config-repo/` in this repo and are pushed to Gitea on first start ([M41](ASSUMPTIONS.md#delivery)), because the submission is a zip without Docker volumes ([D18](ASSUMPTIONS.md#decided)).

```mermaid
flowchart LR
    R["config-repo/ in this repo"] -->|"MS1–MS4: read directly"| L["Loader"]
    R -->|"first start, from MS5: bootstrap creates it if missing"| G["Gitea config repo"]
    T["Teams"] -->|"PRs"| G
    G -->|"merge webhook, reload"| L
```

- **Not designed:** spec schema ([AQ5](#open-design-questions)), config repo layout ([AQ12](#open-design-questions)).

## Tools and integrations

**Outline.** One MCP server per system plus `coding-agent` ([M4](ASSUMPTIONS.md#composition), [D16](ASSUMPTIONS.md#decided)), all reached through the tool gateway.
- The tool gateway is a Pydantic AI capability around every tool call, plus the MCP client that carries the requester's identity to each server on every run ([M32](ASSUMPTIONS.md#delivery)).
- **Not designed:** transport ([AQ8](#open-design-questions)), the tool list and risk class of each tool, and which side posts to Mattermost ([AQ11](#open-design-questions)).

## Model access

**Outline.** All model calls go through the model gateway ([M28](ASSUMPTIONS.md#observability-and-quality)), a thin module over Pydantic AI's model layer.
- **Decided:** upstream calls go through Vercel AI Gateway's Anthropic Messages endpoint; a per-machine switch calls Anthropic directly, for local evals and for anyone with only an Anthropic key ([D20](ASSUMPTIONS.md#decided)). Until a live multi-turn test shows Vercel passes thinking blocks and caching through, the switch is the fallback.
- **Not designed:** provider and models ([AQ9](#open-design-questions)), routing rules, the switch's variable names.

## Interfaces

**Decided.** Only where a second implementation exists now ([M3](ASSUMPTIONS.md#composition)): model provider, tools, chat interface, trigger sources, coding-agent backend. Everything else is a plain module with one entry point.

## Observability, audit and cost

**Outline.** Audit, cost and latency are read from the audit log ([S3](ASSUMPTIONS.md#simplifications)); traces are for debugging and are access-controlled ([M25](ASSUMPTIONS.md#observability-and-quality), [M26](ASSUMPTIONS.md#observability-and-quality)).
- **Decided:** traces go to Arize Phoenix as OpenTelemetry spans ([M25](ASSUMPTIONS.md#observability-and-quality)). The export passes through redaction and through Arize's span processor for Pydantic AI, which Phoenix needs to show model replies.
- **Checked on Phoenix 22.0.1:** a run shows as a tree of agent, model and tool steps with messages, tool calls and token counts; a redacted secret stayed redacted; sending spans needs an API key, because login is on by default.
- **Not designed:** where Phoenix keeps its data (its own SQLite volume or the platform's Postgres), and how per-team trace access maps onto Phoenix's users and projects.

The options compared, on 2026-11-28:

| Option | For | Against |
|---|---|---|
| Arize Phoenix | Since 15.10 it reads OpenTelemetry LLM spans directly and shows messages, tool calls and token counts | Elastic License 2.0: free to self-host, but not to offer as a hosted service |
| Jaeger | Apache-2.0, a CNCF project | Shows LLM data only as raw span attributes; its LLM view is still a preview |
| Pydantic Logfire | Made by the Pydantic AI team | Hosted, or self-hosted only on the Enterprise plan and Kubernetes; this environment is offline |

- **Not designed:** reports and alert thresholds.

## Repo layout

**Decided.** One repo as a uv workspace ([M32](ASSUMPTIONS.md#delivery), [M40](ASSUMPTIONS.md#delivery)). Reasons and alternatives are in M40.

```
packages/
  platform/          core app: one package, modules inside (S1)
  mcp-gitea/         one package per MCP server; never imports the core
  mcp-redmine/
  mcp-bookstack/
  mcp-mattermost/
  mcp-coding-agent/
config-repo/         default platform agents, pushed to Gitea on first start (M41)
scripts/             project-wide scripts
.agents/             coding-agent tooling only
seed/, *-init/       the provided environment
```

- **Not designed:** modules inside the core package ([AQ2](#open-design-questions)). Package names may change when they're created.

## Deployment

**Outline.** The app joins the existing Docker Compose stack, next to one Arize Phoenix container ([M30](ASSUMPTIONS.md#delivery)). One command starts everything ([H9](ASSUMPTIONS.md#high-confidence)).
- **Decided:** a one-shot bootstrap, the app image in a bootstrap role, sets up the four systems on first start: the config repo, bot accounts, tokens and webhooks. It only creates what's missing ([M41](ASSUMPTIONS.md#delivery)).
- **Not designed:** which bot accounts and tokens, and how tokens reach the secrets store ([AQ10](#open-design-questions)).

## Verification

**Outline.** Module checks, layer checks and full gates, with fakes at the interfaces ([D17](ASSUMPTIONS.md#decided), [M36](ASSUMPTIONS.md#verification)–[M39](ASSUMPTIONS.md#verification)).
- **Not designed:** tooling and commands, how spec PRs run evals ([AQ13](#open-design-questions)).

## Open design questions

Decide each one by the milestone that needs it, then record the answer here and in [ASSUMPTIONS.md](ASSUMPTIONS.md).

| ID | Question | Needed by |
|---|---|---|
| AQ1 | Agent-loop framework. **Answered:** Pydantic AI ([M32](ASSUMPTIONS.md#delivery), [decision](decisions/agent-loop.md)) | Answered |
| AQ2 | Module layout inside the core package. The repo layout is settled ([Repo layout](#repo-layout)) | [MS0](MILESTONES.md#ms0-project-skeleton-and-fast-checks) |
| AQ3 | Run-state and audit-log tables, v1, and how state is saved at each step: our own hook, Harness `StepPersistence` or a durable-engine capability | [MS1](MILESTONES.md#ms1-execution-core) |
| AQ4 | Event format, v1 | [MS1](MILESTONES.md#ms1-execution-core) |
| AQ5 | Platform-agent spec schema, minimal v1 | [MS1](MILESTONES.md#ms1-execution-core) |
| AQ6 | Policy rule format and layering details | [MS2](MILESTONES.md#ms2-policy-identity-and-the-tool-gateway) |
| AQ7 | Team lookup: which sources, in which order ([H4](ASSUMPTIONS.md#high-confidence)) | [MS2](MILESTONES.md#ms2-policy-identity-and-the-tool-gateway) |
| AQ8 | MCP transport: in-process, subprocess or HTTP. Sending the requester's identity per run was only checked over HTTP headers; a subprocess has no headers, so identity would travel in call metadata | [MS2](MILESTONES.md#ms2-policy-identity-and-the-tool-gateway) |
| AQ9 | LLM provider and models ([Q2](ASSUMPTIONS.md#q2-llm-provider-and-data-policy)). The hosted gateway is answered: Vercel AI Gateway, with a per-machine switch to Anthropic ([D20](ASSUMPTIONS.md#decided)) | [MS3](MILESTONES.md#ms3-mattermost-and-the-first-real-conversation) |
| AQ10 | Which bot accounts and tokens the bootstrap creates, and how tokens reach the secrets store ([M41](ASSUMPTIONS.md#delivery)) | [MS3](MILESTONES.md#ms3-mattermost-and-the-first-real-conversation) |
| AQ11 | Chat adapter or Mattermost MCP server: which posts replies, reactions and approvals | [MS3](MILESTONES.md#ms3-mattermost-and-the-first-real-conversation) |
| AQ12 | Config repo layout. The defaults live in `config-repo/` ([M41](ASSUMPTIONS.md#delivery)) | [MS5](MILESTONES.md#ms5-configuration-as-code) |
| AQ13 | How spec PRs run evals: Gitea Actions or a platform check | [MS5](MILESTONES.md#ms5-configuration-as-code) |
| AQ14 | Front-door bot name | [MS7](MILESTONES.md#ms7-agents-working-together) |
| AQ15 | Tracing UI. **Answered:** Arize Phoenix ([M25](ASSUMPTIONS.md#observability-and-quality)) | Answered |
| AQ16 | Eval tool: pydantic-evals, Promptfoo or our own runner ([M27](ASSUMPTIONS.md#observability-and-quality)) | [MS4](MILESTONES.md#ms4-knowledge-and-the-seed-data-use-cases) |
