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
    P -->|"redacted traces"| T["Jaeger or Phoenix"]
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
    EX --> DB[("Postgres: events, jobs, run journal, notes, secrets")]
    EV --> DB
    EX -.-> OT
```

| Component | Does | Status | Refs |
|---|---|---|---|
| Chat adapter | Mattermost intake, reactions, progress, approval cards, replies, audience check | Outline | [H1](ASSUMPTIONS.md#high-confidence), [M23](ASSUMPTIONS.md#guardrails), [M35](ASSUMPTIONS.md#triggers) |
| Trigger adapters | Gitea and Redmine webhooks, schedules | Outline | [M19](ASSUMPTIONS.md#triggers) |
| Events and jobs | One event format, duplicate check, per-team queue | Outline | [S2](ASSUMPTIONS.md#simplifications), [M18](ASSUMPTIONS.md#execution) |
| Execution | Agent loop, durable runs, waits, budgets | Outline | [M14](ASSUMPTIONS.md#execution), [M17](ASSUMPTIONS.md#execution) |
| Management | Loads versioned specs, policies and skills from the config repo | Outline | [M2](ASSUMPTIONS.md#composition), [S7](ASSUMPTIONS.md#simplifications) |
| Policy | Default-deny layered rules, risk classes, approval decisions | Outline | [M9](ASSUMPTIONS.md#identity-and-policy), [M10](ASSUMPTIONS.md#identity-and-policy) |
| Tool gateway | Policy check, credentials, acting as the user, idempotent writes | Outline | [M4](ASSUMPTIONS.md#composition), [M15](ASSUMPTIONS.md#execution), [S4](ASSUMPTIONS.md#simplifications) |
| Model gateway | Provider access, routing, keys, token accounting | Outline | [M28](ASSUMPTIONS.md#observability-and-quality) |
| Telemetry | OpenTelemetry spans and JSON logs, redacted before export | Decided | [D13](ASSUMPTIONS.md#decided), [M25](ASSUMPTIONS.md#observability-and-quality) |

The front-door bot isn't a component: it's a platform agent whose only tool is a handoff ([M34](ASSUMPTIONS.md#triggers)).

## Request lifecycle

**Outline.** A mention in a thread, end to end. Every step is written to the run journal.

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
        TG->>S: call as the requester, with an idempotency key
        S-->>TG: result
        TG-->>EX: result, marked untrusted
    end
    EX->>CA: reply after the audience check
    CA->>MM: reply in thread, check mark reaction
```

## Execution model

**Outline.** [M14](ASSUMPTIONS.md#execution), [M15](ASSUMPTIONS.md#execution), [M17](ASSUMPTIONS.md#execution), [S3](ASSUMPTIONS.md#simplifications).
- An event becomes a job; a worker claims it and runs it as a series of journaled steps.
- Step kinds include model calls, tool calls, policy decisions, waits (approval or external job) and replies.
- On resume, finished steps are replayed from the journal, never re-run.
- **Not designed:** journal schema and step kinds ([AQ3](#open-design-questions)), retry and timeout values.

## Identity, permissions and policy

**Outline.** [D4](ASSUMPTIONS.md#decided), [M8](ASSUMPTIONS.md#identity-and-policy)–[M13](ASSUMPTIONS.md#identity-and-policy), [S4](ASSUMPTIONS.md#simplifications).
- Every run carries a principal: requester, agent and team. Event runs use the agent's owning team.
- Effective permissions are the overlap of agent grants, the requester's access and team policy.
- **Not designed:** policy rule format ([AQ6](#open-design-questions)), team lookup sources ([AQ7](#open-design-questions)).

## Data and storage

**Not designed.** Postgres holds events, jobs, the run journal, notes, the config cache and secrets ([M30](ASSUMPTIONS.md#delivery)). Every row carries a team, with row-level security from the first table ([M13](ASSUMPTIONS.md#identity-and-policy)).

## Platform-agent configuration

**Outline.** Versioned specs, policies and skills per team in the Gitea config repo, reloaded on merge ([M2](ASSUMPTIONS.md#composition), [M5](ASSUMPTIONS.md#composition), [S7](ASSUMPTIONS.md#simplifications)). The loader reads a directory, so local files work before the config repo exists.
- **Not designed:** spec schema ([AQ5](#open-design-questions)), config repo layout and where defaults live in this repo ([AQ12](#open-design-questions)).

## Tools and integrations

**Outline.** One MCP server per system plus `coding-agent` ([M4](ASSUMPTIONS.md#composition), [D16](ASSUMPTIONS.md#decided)), all reached through the tool gateway.
- **Not designed:** transport ([AQ8](#open-design-questions)), the tool list and risk class of each tool, and which side posts to Mattermost ([AQ11](#open-design-questions)).

## Model access

**Outline.** All model calls go through the model gateway ([M28](ASSUMPTIONS.md#observability-and-quality)).
- **Not designed:** provider ([AQ9](#open-design-questions)), routing rules.

## Interfaces

**Decided.** Only where a second implementation exists now ([M3](ASSUMPTIONS.md#composition)): model provider, tools, chat interface, trigger sources, coding-agent backend. Everything else is a plain module with one entry point.

## Observability, audit and cost

**Outline.** Audit, cost and latency are read from the run journal; traces are for debugging and are access-controlled ([M25](ASSUMPTIONS.md#observability-and-quality), [M26](ASSUMPTIONS.md#observability-and-quality)).
- **Not designed:** reports and alert thresholds.

## Deployment

**Outline.** The app joins the existing Docker Compose stack, next to one tracing UI container ([M30](ASSUMPTIONS.md#delivery)). One command starts everything ([H9](ASSUMPTIONS.md#high-confidence)).
- **Not designed:** bot account and token provisioning ([AQ10](#open-design-questions)).

## Verification

**Outline.** Module checks, layer checks and full gates, with fakes at the interfaces ([D17](ASSUMPTIONS.md#decided), [M36](ASSUMPTIONS.md#verification)–[M39](ASSUMPTIONS.md#verification)).
- **Not designed:** tooling and commands, how spec PRs run evals ([AQ13](#open-design-questions)).

## Open design questions

Decide each one by the milestone that needs it, then record the answer here and in [ASSUMPTIONS.md](ASSUMPTIONS.md).

| ID | Question | Needed by |
|---|---|---|
| AQ1 | Language and agent-loop framework ([M32](ASSUMPTIONS.md#delivery)) | [MS0](MILESTONES.md#ms0-project-skeleton-and-fast-checks) |
| AQ2 | Repo and module layout. Already settled: project-wide scripts go in `scripts/`, coding-agent tooling in `.agents/` | [MS0](MILESTONES.md#ms0-project-skeleton-and-fast-checks) |
| AQ3 | Run journal schema and step kinds, v1 | [MS1](MILESTONES.md#ms1-durable-execution-core) |
| AQ4 | Event format, v1 | [MS1](MILESTONES.md#ms1-durable-execution-core) |
| AQ5 | Platform-agent spec schema, minimal v1 | [MS1](MILESTONES.md#ms1-durable-execution-core) |
| AQ6 | Policy rule format and layering details | [MS2](MILESTONES.md#ms2-policy-identity-and-the-tool-gateway) |
| AQ7 | Team lookup: which sources, in which order ([H4](ASSUMPTIONS.md#high-confidence)) | [MS2](MILESTONES.md#ms2-policy-identity-and-the-tool-gateway) |
| AQ8 | MCP transport: in-process, subprocess or HTTP | [MS2](MILESTONES.md#ms2-policy-identity-and-the-tool-gateway) |
| AQ9 | LLM provider ([Q2](ASSUMPTIONS.md#q2-llm-provider-and-data-policy)) | [MS3](MILESTONES.md#ms3-mattermost-and-the-first-real-conversation) |
| AQ10 | Bot account and token provisioning | [MS3](MILESTONES.md#ms3-mattermost-and-the-first-real-conversation) |
| AQ11 | Chat adapter or Mattermost MCP server: which posts replies, reactions and approvals | [MS3](MILESTONES.md#ms3-mattermost-and-the-first-real-conversation) |
| AQ12 | Config repo layout, and where platform-agent defaults live in this repo | [MS5](MILESTONES.md#ms5-configuration-as-code) |
| AQ13 | How spec PRs run evals: Gitea Actions or a platform check | [MS5](MILESTONES.md#ms5-configuration-as-code) |
| AQ14 | Front-door bot name | [MS7](MILESTONES.md#ms7-agents-working-together) |
