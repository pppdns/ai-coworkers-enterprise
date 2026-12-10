# Architecture

**Draft.** The overall shape is decided; most internals aren't designed yet. Reasons and confidence levels for each choice are in [ASSUMPTIONS.md](ASSUMPTIONS.md), and the build order is in [MILESTONES.md](MILESTONES.md). "Agent" means a platform agent.

Each section is marked:
- **Decided:** settled; change only with a recorded decision.
- **Outline:** the shape is agreed, details are open.
- **Not designed:** placeholder.

Inside an Outline section, a bullet that starts with **Decided:** or **Not designed:** has that status.

Open design questions have IDs `AQ1`… and are listed [at the end](#open-design-questions).

## Context

**Decided.** The platform runs beside a company's tools and acts in them on behalf of people, through one connector per tool ([D30](ASSUMPTIONS.md#decided)). The connectors built so far are shown, the dotted ones built offline and not yet checked against the tool ([R19](MILESTONES.md#r19-popular-connectors)); agents, policies and connectors ship with the app ([D29](ASSUMPTIONS.md#decided)). README's diagram shows the planned ones too ([D44](ASSUMPTIONS.md#decided)).

```mermaid
flowchart LR
    U["Employees"] -->|"mention, DM"| MM["Chat: Mattermost"]
    MM <-->|"REST and WebSocket"| P["Agent platform"]
    P -->|"tools, as the requester"| G["Git: Gitea"]
    P -.->|"tools, checked as the requester"| GH["Git: GitHub, built, not checked live"]
    P -->|"tools, as the requester"| R["Tickets: Redmine"]
    P -.->|"tools, checked as the requester"| LI["Tickets: Linear, built, not checked live"]
    P -->|"tools, checked as the requester"| B["Docs: BookStack or Wiki.js"]
    P -->|"model calls"| L["LLM provider"]
    P -->|"redacted traces"| T["Arize Phoenix"]
    DEV["Developers"] -->|"agents, policies, connectors in this repo"| P
```

## Components

**Outline.** One app image with an API role and a worker role ([S1](ASSUMPTIONS.md#simplifications)), plus Postgres.

```mermaid
flowchart TB
    subgraph APP["Platform app"]
        CH["Chat connector (Mattermost)"]
        EV["Events and jobs"]
        EX["Execution: workers, agent loop"]
        MGMT["Management: specs, policies"]
        PO["Policy"]
        TG["Tool gateway"]
        MG["Model gateway"]
        OT["Telemetry with redaction"]
    end
    CH --> EV
    EV --> EX
    MGMT --> EX
    MGMT --> PO
    EX -->|"progress, approvals, replies"| CH
    EX --> MG
    EX --> TG
    TG -->|"allow, deny or needs approval"| PO
    TG --> MCP["MCP servers of the enabled connectors, inside the worker: Mattermost, Gitea, Redmine, BookStack, Wiki.js; GitHub and Linear built, not checked live"]
    MG --> LLM["LLM provider or scripted fake"]
    EX --> DB[("Postgres: events, jobs, run state, audit log, secrets")]
    EV --> DB
    EX -.-> OT
```

| Component | Does | Status | Refs |
|---|---|---|---|
| Chat interface and connector | The chat interface (`chat`): intake, reactions, progress, approval cards, replies, the restricted-source note, built in MS3; implemented by the chat connector, Mattermost today (`connectors/mattermost/`, R10) | Decided | [H1](ASSUMPTIONS.md#high-confidence), [M23](ASSUMPTIONS.md#guardrails), [M35](ASSUMPTIONS.md#triggers), [S22](ASSUMPTIONS.md#simplifications) |
| Connectors | One object per tool in one list: its type, settings, MCP server and setup; agents resolve against the enabled ones ([R4](MILESTONES.md#r4-connector-registry-and-agent-resolution)) | Decided | [D30](ASSUMPTIONS.md#decided), [D31](ASSUMPTIONS.md#decided), [D32](ASSUMPTIONS.md#decided) |
| Trigger adapter | Schedules (`triggers`): a deployment's schedule file; every worker ticks, and each due slot becomes one event, answered in its channel by the agent's bot ([R15](MILESTONES.md#r15-scheduled-work)) | Decided | [M19](ASSUMPTIONS.md#triggers), [D40](ASSUMPTIONS.md#decided) |
| Events and jobs | One event format, duplicate check, one queue | Outline | [S2](ASSUMPTIONS.md#simplifications), [M18](ASSUMPTIONS.md#execution) |
| Execution | Pydantic AI's agent loop, runs that resume, waits, budgets | Outline | [M14](ASSUMPTIONS.md#execution), [M17](ASSUMPTIONS.md#execution), [M32](ASSUMPTIONS.md#delivery) |
| Management | Loads versioned specs and policies from `agents/` in the app image | Outline | [M2](ASSUMPTIONS.md#composition), [M41](ASSUMPTIONS.md#delivery) |
| Policy | Default-deny layered rules, risk classes, approval decisions | Outline | [M9](ASSUMPTIONS.md#identity-and-policy), [M10](ASSUMPTIONS.md#identity-and-policy) |
| Tool gateway | Policy check, credentials, acting as the user, no repeated writes | Outline | [M4](ASSUMPTIONS.md#composition), [M15](ASSUMPTIONS.md#execution), [S4](ASSUMPTIONS.md#simplifications) |
| Model gateway | Provider access through Pydantic AI, the platform's key ([S20](ASSUMPTIONS.md#simplifications)), token accounting | Outline | [M28](ASSUMPTIONS.md#observability-and-quality) |
| Telemetry | OpenTelemetry spans and JSON logs, redacted before export | Decided | [D13](ASSUMPTIONS.md#decided), [M25](ASSUMPTIONS.md#observability-and-quality) |

## Request lifecycle

**Outline.** A mention in a thread, end to end. Every step is written to the audit log ([S3](ASSUMPTIONS.md#simplifications)).

```mermaid
sequenceDiagram
    actor U as Requester
    participant MM as Chat tool (Mattermost)
    participant CA as Chat connector
    participant EX as Execution
    participant MG as Model gateway
    participant TG as Tool gateway
    participant S as Git, tickets or docs tool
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
    EX->>CA: reply, noting a restricted source
    CA->>MM: reply in thread, check mark reaction
```

## Execution model

**Outline.** [M14](ASSUMPTIONS.md#execution), [M15](ASSUMPTIONS.md#execution), [M17](ASSUMPTIONS.md#execution), [M32](ASSUMPTIONS.md#delivery), [S3](ASSUMPTIONS.md#simplifications).
- **Decided:** Pydantic AI's `Agent` runs the loop ([decision](decisions/agent-loop.md)). One generic loop runs every agent from its spec ([S6](ASSUMPTIONS.md#simplifications)).
- An event becomes a job; a worker claims it and starts or continues a run.
- The platform's checks run as Pydantic AI capabilities around each model call and tool call, with policy outermost ([M32](ASSUMPTIONS.md#delivery)).
- Saved state, crash recovery and waits follow [M14](ASSUMPTIONS.md#execution). Each continuation after a wait is a new Pydantic AI run on the same conversation, so one platform run can span several.

```mermaid
stateDiagram-v2
    [*] --> Queued: event accepted
    Queued --> Running: worker claims the job
    Running --> Running: step finished, state saved
    Running --> Waiting: needs an approval or a late tool result
    Waiting --> Queued: answer arrives
    Running --> Queued: worker crashed, job claimed again
    Running --> Done: reply posted
    Running --> Failed: out of budget, or an error that can't be retried
    Done --> [*]
    Failed --> [*]
```

- **Decided:** one of the platform's capabilities saves the run's messages after every step, tool results included ([M14](ASSUMPTIONS.md#execution)). The tables are in [Data and storage](#data-and-storage).
- **Decided:** a worker holds a lease on the job it runs and renews it. An expired lease is how a crash is noticed ([M14](ASSUMPTIONS.md#execution)). One worker runs a set number of jobs at once ([M18](ASSUMPTIONS.md#execution)).
- **Decided (MS1):** the values, all settings (`COWORKERS_*`): a 30 s lease renewed every 10 s; 3 attempts, then the run fails; a retry waits 2^attempt s (at most 60), jittered ([M16](ASSUMPTIONS.md#execution)); 4 jobs at once per worker; a worker wakes on `NOTIFY coworkers_jobs` and also looks every 5 s ([S2](ASSUMPTIONS.md#simplifications)). Default run limits: 30 model requests, 400,000 tokens, $5 and 600 s of running time; a spec can only lower them ([M17](ASSUMPTIONS.md#execution)).
- **Decided (MS1):** one wait for approvals and late results ([M14](ASSUMPTIONS.md#execution)). Answers collect on the run's row; once every call it waits on has one, a continue job is queued. A limit, a bad spec or a missing provider fails the run at once; other errors are retried.
- **Decided (MS1, MS2, MS3):** the checks around the loop, outermost first: the outer slot (tracing), the policy check, the progress post (MS3), the audit entry for each model call, the repeat check, then the save after each step. Waits are raised outside the tool call, because an MCP server can't raise them across the protocol: an approval by the policy check.

## Identity, permissions and policy

**Outline.** [D4](ASSUMPTIONS.md#decided), [M8](ASSUMPTIONS.md#identity-and-policy)–[M13](ASSUMPTIONS.md#identity-and-policy), [S4](ASSUMPTIONS.md#simplifications).
- Every run carries a principal: requester, agent and team. The team is the agent's owning team. A run nobody asked for, such as a scheduled one ([M19](ASSUMPTIONS.md#triggers)), has no requester: it acts as the agent's bot, with an account of its own in each tool and the access its groups there give it ([D40](ASSUMPTIONS.md#decided)). Where a tool can't act as the requester (BookStack, Wiki.js), every write is the bot's, checked against both the requester and the bot (R15c).
- Effective permissions are the overlap of agent grants, the requester's access and team policy.
- **Decided (R11):** a person's teams come from a directory: the connector `COWORKERS_DIRECTORY` names (Redmine's groups in development), or else the team file `COWORKERS_TEAM_FILE` names, or else nobody is in a team ([D33](ASSUMPTIONS.md#decided), [H4](ASSUMPTIONS.md#high-confidence), R12). It's asked again on every job, and one that can't be read makes the requester no member for that job. A run's team is the agent's owning team; the requester's teams only decide whether rules treat them as a member.
- **Decided:** the rule format ([M9](ASSUMPTIONS.md#identity-and-policy)). Inside a layer the first matching rule decides, and no match means deny. Across the company, team and agent layers the strictest answer wins. The agent's layer is its spec's resolved tools, the enabled connectors' blocks (R4).

```yaml
# agents/company/policy.yaml
version: 1
rules:
  - {tools: ["*"], risk: [read, write], effect: allow}        # the risk-class defaults (M10)
  - {tools: ["*"], risk: [hard_write, external], effect: ask}
```

```yaml
# agents/teams/eng-billing/policy.yaml
version: 1
rules:
  - {tools: ["redmine.*"], requester: member, effect: allow}                 # the team's own people
  - {tools: ["redmine.search_issues", "redmine.get_issue"], effect: allow}   # anyone else: reads only
```

- With these two files and an agent whose tools include `redmine.close_issue` (`hard_write`): a team member's call gets *ask*, because the agent and the team say allow, the company says ask, and the strictest wins. The same call from someone outside the team gets *deny*, because no team rule matches. A tool that isn't in the agent's `tools` list is denied whatever the other layers say.
- **Decided (MS2):** the policy check is a capability around every tool call, outside the other checks ([M32](ASSUMPTIONS.md#delivery)). It audit-logs each decision with every layer's answer. *Deny* ends the call as a failure the model sees, *ask* pauses the run until the requester answers, and an approved call is logged again with `approved: true`. A tool with no risk class is denied by a fourth layer, `platform`. The file schemas are in `management`, the engine in `policy`.
- **Decided (MS2):** acting as the requester in Redmine. The tool gateway builds the Redmine server with the API key of the shared agent account, a Redmine admin ([S12](ASSUMPTIONS.md#simplifications)). The server sends `X-Redmine-Switch-User` with the requester from each call's metadata ([S4](ASSUMPTIONS.md#simplifications)).
- **Decided (MS2):** reads of run data go through `rundata` ([M13](ASSUMPTIONS.md#identity-and-policy)). The requester and the logins in `COWORKERS_PLATFORM_ADMINS` see a run's audit entries; nobody else does, and an admin's view is logged as `run_viewed`.
- **Decided (R11):** a person is their chat login; their account in each tool is the connector's override, the same login (`MATCH_BY=login`), or the one account with their chat email, and else none, never the login instead ([D38](ASSUMPTIONS.md#decided)). `connectors.ToolAccounts` finds it; the tool gateway sends it as `_meta.act_as`, with the chat login as `_meta.requester`, and fails the call when there's none. With no requester, `_meta.act_as` is the bot's own account, marked `_meta.as_bot` (R15a, [D40](ASSUMPTIONS.md#decided)).

```mermaid
flowchart LR
    chat["Chat: login sam.lee"] --> gw["Tool gateway"]
    gw -->|"override? match by login? email?"| acc["ToolAccounts"]
    acc -->|"email from the chat tool"| chat
    gw -->|"act_as: slee (found by email)"| gitea["Gitea server (Sudo)"]
    gw -->|"act_as: sam (override)"| redmine["Redmine server (switch user)"]
    gw -->|"act_as: their email"| bookstack["BookStack server (checks)"]
    dir["Directory: Redmine groups"] -->|"their Redmine account's groups"| policy["Policy: member?"]
    acc --> dir
```

- **Not designed:** matching on a tool's arguments. The company-wide deny on restricted sources, which needs it, is deferred ([D25](ASSUMPTIONS.md#decided), [F39](FUTURE_WORK.md#f39-company-wide-deny-on-restricted-sources)).

## Events

**Decided.** Version 1 of the event format ([M19](ASSUMPTIONS.md#triggers)). Every trigger writes the same envelope:

| Field | Holds |
|---|---|
| `version` | `1`. It changes only when a field changes meaning; a new `kind` doesn't change it |
| `id` | Given at intake |
| `source` | the chat connector's name, such as `mattermost` ([R10](MILESTONES.md#r10-chat-as-a-connector-type)); `schedule` for a schedule's slot ([M19](ASSUMPTIONS.md#triggers)). Any lowercase name (`^[a-z][a-z0-9_]*$`), so a new connector needs no migration |
| `kind` | `message` starts a run, a schedule's slot too. `approval` continues a waiting one |
| `dedup_key` | Unique per source event: `<source>:post:<message id>:<team>/<agent>` for a message (`mattermost:post:…` today, R10), so a post that mentions two agents starts a run for each; `approval:<run>:<tool call>:<login>` for an answer, so someone else's refused click doesn't use up the requester's (both changed in MS3); `schedule:<name>:<slot in UTC>` for a schedule's slot, so it runs once however many workers tick (R15). A second event with the same key is dropped |
| `occurred_at` | When it happened at the source |
| `agent`, `team` | The agent addressed (its spec's file name) and its owning team |
| `requester` | The person's chat login, the platform's name for them; their account in each tool is found per call ([D38](ASSUMPTIONS.md#decided), R11); empty for a scheduled run ([M19](ASSUMPTIONS.md#triggers)), which acts as its bot ([D40](ASSUMPTIONS.md#decided)) |
| `reply_to` | Where the answer goes: channel, thread and post; for a schedule, the channel alone, where the answer is a new post. Only the chat adapter reads it |
| `payload` | By kind. `message`: the text. `approval`: the run, the tool call and the answer |

## Data and storage

**Outline.** The tables below are decided for MS1 and MS2. The platform has its own database and role in the existing Postgres container ([M30](ASSUMPTIONS.md#delivery)). Every row of run data carries its team and its requester, if there is one, and is read through one module that filters by the reader ([M13](ASSUMPTIONS.md#identity-and-policy)). No row-level security ([S16](ASSUMPTIONS.md#simplifications)).

| Table | Written by | Holds |
|---|---|---|
| `events` | `events` | One row per accepted event: the [envelope](#events) |
| `jobs` | `jobs` | One row per piece of work, which is to start a run or to continue it after an answer: the run, the event, status, lease and attempts |
| `runs` | `runs` | One row per run: agent, spec version, status (the states in [Execution model](#execution-model)), the saved messages, pending approvals and tool calls, usage so far, and the error if it failed |
| `audit_log` | `audit` | One row per thing that happened: kind, step, tool, tool call ID, write key, trace ID, and a JSON body in a versioned schema |
| `secrets` | `secrets` | One row per credential (MS2): its name, and its value encrypted with AES-256-GCM ([M12](ASSUMPTIONS.md#identity-and-policy)) |

- **`audit_log` is append-only:** a trigger rejects updates and deletes ([S3](ASSUMPTIONS.md#simplifications)). Kinds in v1: run started, model call, policy decision (from MS2), tool call with its result, tool call repeated, approval asked, approval answered, tool result delivered, run finished, run failed, run viewed (from MS2). Bodies are redacted before they're stored ([D13](ASSUMPTIONS.md#decided)).
- **The repeat check is a unique index** on the run and the write key in `audit_log` ([M15](ASSUMPTIONS.md#execution)). Only the tool-call entry of a write that succeeded carries a key, so a failed write can be tried again.
- **Phoenix's tables are in the same database, in a `phoenix` schema** that only Phoenix's role can use ([M30](ASSUMPTIONS.md#delivery)). The trace ID on each audit row links a run's audit entries to its trace.
- **Workers claim jobs** with `FOR UPDATE SKIP LOCKED` ([S2](ASSUMPTIONS.md#simplifications)).
- **Migrations are numbered SQL files** ([M43](ASSUMPTIONS.md#delivery)). Column types and indexes are in MS1's `0001`–`0004` and MS2's `0005`, one table each. `runs` also keeps the answers a waiting run has received and its running time so far.
- **Decided:** the secrets store's key is made by the stack and kept in a named volume ([M12](ASSUMPTIONS.md#identity-and-policy)).
- **Decided (MS2):** the secrets table. `ciphertext` holds the nonce, then the encrypted value, with the name as associated data, so a row copied under another name doesn't decrypt. The key is `secrets_key` in the `platform-secrets` volume.

## Platform-agent configuration

**Outline.** Versioned specs and policies per team in `agents/`, in this repo, shipped in the app image and read by the loader ([M2](ASSUMPTIONS.md#composition), [M41](ASSUMPTIONS.md#delivery)). Developers change them in code, reviewed like any change ([D29](ASSUMPTIONS.md#decided)).

- **Decided (R4):** spec schema v2 ([M2](ASSUMPTIONS.md#composition), [D32](ASSUMPTIONS.md#decided)). The folder gives the team and the file name gives the agent's name; unknown fields are rejected. `tools` has a block per connector the agent supports, and `needs` the connector types it can't work without. A spec loads against the enabled connectors: a block for no built-in connector is refused; a disabled connector's block is dropped; an agent a needed type has no enabled connector for is off, with a log line saying why, and gets no bot or runs.

```yaml
# agents/teams/eng-billing/agents/triage-bot.yaml
version: 2
description: Files and follows up tickets for the Billing team.
model: default            # an entry in the platform's model list, not a provider
bot: triage-bot           # optional: its bot's name in chat, else the file name (MS3); it must follow the chat connector's rule (R10)
instructions: |
  You are the Billing team's triage coworker.
needs: [tickets, git]     # connector types it can't work without; else it's off
tools:                    # a block per connector; resolved, also the agent's policy layer (M9)
  redmine: [search_issues, create_issue]   # the model sees redmine_search_issues (D31)
  gitea: [get_pull_request]
  bookstack: [search]     # docs isn't needed: with BookStack off, only this block drops
limits:                   # optional; can only lower the platform's defaults (M17)
  steps: 20
```

- **Decided:** four paths, because MS1 and MS2 read them: `teams/<team>/agents/<name>.yaml`, `teams/<team>/policy.yaml`, `company/policy.yaml` and `company/teams.yaml`, the team file ([H4](ASSUMPTIONS.md#high-confidence)); R12 moved the team file out, to a path setting. MS4 added `company/agents/<name>.yaml`, a company-wide agent with an `owner` team ([M44](ASSUMPTIONS.md#composition)).
- **Decided (MS4):** eval suites at `company/evals/<agent>.yaml` and `teams/<team>/evals/<agent>.yaml` ([M27](ASSUMPTIONS.md#observability-and-quality)).
- **Not designed:** instructions per connector, for an agent whose prompt names one tool's ways (CODEOWNERS, a wiki's layout) once a type has a second connector ([R13](MILESTONES.md#r13-connector-kit-and-the-first-new-connector)); skills ([F44](FUTURE_WORK.md#f44-skills)).

## Tools and integrations

**Outline.** One MCP server per connector ([M4](ASSUMPTIONS.md#composition), [D30](ASSUMPTIONS.md#decided)), each with its own tools ([D31](ASSUMPTIONS.md#decided)), all reached through the tool gateway.
- The tool gateway is a Pydantic AI capability around every tool call, plus the MCP client that carries the requester's identity to each server on every call ([M32](ASSUMPTIONS.md#delivery)).
- **Decided:** the servers run inside the worker process ([M4](ASSUMPTIONS.md#composition), [S21](ASSUMPTIONS.md#simplifications)). Identity travels in each call's MCP metadata, set by the gateway and never by the model. A server gets its credential when the gateway builds it.
- **Decided:** each tool declares its risk class in its MCP metadata (`meta.risk`: `read`, `write`, `hard_write` or `external`), and a tool with none is denied (built in MS1). Redmine's server comes first, with five tools ([M4](ASSUMPTIONS.md#composition)).
- **Decided (MS2):** Redmine's server is built ([packages/mcp-redmine](../packages/mcp-redmine/AGENTS.md)). The gateway gives it its key from the secrets store when the worker starts (today `connectors.build_servers`). A server's error reaches the model as a failed call. The coding agents' `redmine` server is the same package, read-only, over stdio.
- **Decided (MS3):** the chat adapter, not a tool, posts everything a run says to Mattermost ([AQ11](#open-design-questions), M43). Each server marks every object in a result `public` or `restricted`, and the gateway logs it with the result ([S22](ASSUMPTIONS.md#simplifications)). Since MS4 the answer goes where it was asked, with a note when it drew on a restricted source ([D27](ASSUMPTIONS.md#decided)).
- **Decided (MS4):** servers for Gitea, BookStack and Mattermost (reads), each in its own package with contract tests ([packages/mcp-gitea](../packages/mcp-gitea/AGENTS.md), [packages/mcp-bookstack](../packages/mcp-bookstack/AGENTS.md), [packages/mcp-mattermost](../packages/mcp-mattermost/AGENTS.md)). Gitea acts as the requester through `Sudo`; BookStack and Mattermost can't, so their servers check the requester's own permissions first ([M11](ASSUMPTIONS.md#identity-and-policy)). Each system has a shared account the bootstrap makes ([S12](ASSUMPTIONS.md#simplifications)), named by each connector's `ACCOUNT_*` settings (R8a).
- **Decided (R4):** the connector registry ([D30](ASSUMPTIONS.md#decided)). A connector is one object in one list in code (`connectors.CONNECTORS`): its name, type (`chat`, `git`, `tickets`, `docs`), settings model, credential name, MCP server and setup, its part of the bootstrap. No plugin discovery ([M3](ASSUMPTIONS.md#composition)). A deployment turns one on with `COWORKERS_<NAME>__ENABLED=true` and its settings (`COWORKERS_<NAME>__URL`, `__PUBLIC_URL`; for the setup, `__ADMIN_LOGIN`, `__ADMIN_PASSWORD` and the shared account's `__ACCOUNT_LOGIN`, `__ACCOUNT_NAME`, `__ACCOUNT_EMAIL` (R8a); Mattermost also `__TEAM` and `__ACTIONS_URL`; since R11 any connector `__MATCH_BY` and `__ACCOUNTS`, [D38](ASSUMPTIONS.md#decided); since R15a `__BOT_GROUPS`, [D40](ASSUMPTIONS.md#decided)); an enabled one missing a required setting stops the start. The worker builds only the enabled connectors' servers, and the bootstrap sets up only those; one whose setup fails is left out with a log line, so the platform starts without it. `coworkers-platform agents` lists each agent, on or off, and why.
- **Decided (R10):** chat is a connector type. The chat interface (`chat`) covers intake (listening for each bot, the requester's login, the picked-up mark, notes, the approval callback) as well as what runs say, and `FakeChat` implements all of it. A chat connector gives the registry its interface (`Connector.chat`) and its rule for bot names (`Connector.bot_rule`), which specs are checked against; the api and worker take it from the registry (`connectors.load_chat`). Mattermost's adapter, WebSocket intake and bot setup live in `connectors/mattermost/`, its read MCP server stays part of the same connector, and an import contract keeps the rest of the core from importing them. At most one chat connector is on; every agent is reached through it, with no spec field for reach.
- **Outline (R19a):** hosted connectors ([F45](FUTURE_WORK.md#f45-hosted-connectors), [R19](MILESTONES.md#r19-popular-connectors)) run our own MCP servers ([D43](ASSUMPTIONS.md#decided)) and check the requester's access themselves ([D42](ASSUMPTIONS.md#decided)). Their settings default to the vendor's URLs (`HostedSettings`), and each bot is an app the operator makes and installs in the tool (`BOT_APPS`, `Connector.bot_apps`, [D40](ASSUMPTIONS.md#decided)); a credential that's an app key gets its tokens through the connector's own httpx auth (`Connector.client_auth`). GitHub and Linear are built offline; R19b checks them live.

## Model access

**Outline.** All model calls go through the model gateway ([M28](ASSUMPTIONS.md#observability-and-quality)), a thin module over Pydantic AI's model layer.
- **Decided:** upstream calls go through Vercel AI Gateway's Anthropic Messages endpoint; a per-machine switch calls Anthropic directly, for local evals and for anyone with only an Anthropic key ([D20](ASSUMPTIONS.md#decided)). A live multi-turn test with tools showed Vercel passes thinking blocks and caching through (MS3).
- **Decided (MS3):** the switch is `COWORKERS_LLM_ROUTE` (`vercel` or `anthropic`) with `COWORKERS_AI_GATEWAY_API_KEY` or `COWORKERS_ANTHROPIC_API_KEY`; only the worker gets them. Caching uses per-block breakpoints on the instructions, the tool definitions and the last message.
- **Decided:** Anthropic models first. Our pick for the model list is Claude Opus 5.5 as the default, with two cheaper entries ([M28](ASSUMPTIONS.md#observability-and-quality)). OpenAI models join the list in [R17](MILESTONES.md#r17-model-benchmarks-and-a-second-provider), which benchmarks every entry.
- **Not designed:** how OpenAI models are reached ([AQ17](#open-design-questions)).

## Interfaces

**Decided.** Only where a second implementation exists now ([M3](ASSUMPTIONS.md#composition)): model provider, tools, chat interface, trigger sources. Everything else is a plain module with one entry point.

## Observability, audit and cost

**Outline.** Audit, cost and latency are read from the audit log ([S3](ASSUMPTIONS.md#simplifications)); traces are for debugging, and only platform admins can open them ([M25](ASSUMPTIONS.md#observability-and-quality), [M26](ASSUMPTIONS.md#observability-and-quality)).
- **Decided:** traces go to Arize Phoenix as OpenTelemetry spans, redacted before export ([M25](ASSUMPTIONS.md#observability-and-quality); options, tests and settings in [decisions/tracing-ui.md](decisions/tracing-ui.md)).
- **Decided:** Phoenix keeps its data in Postgres, in its own schema of the platform's database ([settings](decisions/tracing-ui.md#settings-for-this-environment)). The stack generates its secrets, the app gets a system API key from the bootstrap, and people sign in with a preset dev password ([secrets and sign-in](decisions/tracing-ui.md#secrets-and-sign-in)). Usage reports and budget alerts are cut ([F33](FUTURE_WORK.md#f33-usage-reports), [F27](FUTURE_WORK.md#f27-per-team-fairness-and-budgets)).
- **Decided:** redaction runs in one place per output: the JSON log formatter and a span exporter that wraps the real one, after Arize's OpenInference processor ([D13](ASSUMPTIONS.md#decided); [packages/platform/AGENTS.md](../packages/platform/AGENTS.md#layout)).

## Repo layout

**Decided.** One repo as a uv workspace ([M32](ASSUMPTIONS.md#delivery), [M40](ASSUMPTIONS.md#delivery)). Reasons and alternatives are in M40.

```
packages/
  platform/          core app: one package, modules inside (S1)
  mcp-gitea/         one package per MCP server; never imports the core
  mcp-github/
  mcp-linear/
  mcp-redmine/
  mcp-bookstack/
  mcp-wikijs/
  mcp-mattermost/
agents/              the built-in agents and policies, shipped in the image (M41), and their eval suites, which aren't
Dockerfile           the app image, one per role (S1)
scripts/             project-wide scripts: up, check, test-layer, verify, eval, seed, check-docs, setup-git-hooks
.githooks/           the pre-commit hook (scripts/check --staged)
.github/workflows/   CI: scripts/check on every push and pull request (R6a)
.agents/             coding-agent tooling only
deploy/              the platform alone against a company's tools (R12): compose.yaml, the env examples, the operator guide;
  platform-init/     one-shot setup of the platform's database, roles and generated secrets (M30)
docker-compose.yml   the development stack: deploy/compose.yaml with dev/'s settings, plus the seed's tools
demo/                the demo video's pipeline, generated from code with HyperFrames (D44); DEMO.mp4 at the root is its render
dev/                 development only (D34, R12):
  seed/              the development seed: Meterwise, its storylines and content
  devseed/           the seed's models, offline check, seeders and seed stack (admins, snapshots); never imported by the product
  compose.yaml       the seed's tools
  platform.env       the dev stack's settings (a deployment's coworkers.env); compose.env its secrets; platform.yaml its additions
  team-file.yaml     the seed's team file (H4), generated by scripts/seed teams
```

- **Decided:** modules inside the core package, listed from the top layer down. Imports only go down; rules and reasons are in [M43](ASSUMPTIONS.md#delivery).

```
packages/platform/
  src/coworkers_platform/
    cli/            entry point: api, worker and bootstrap roles; run inspection (runs show, M39); agents
    api/            HTTP: health; the chat intake and POST /<connector>/actions (MS3, R10)
    console/        the web console for platform admins: sign-in through the chat connector, runs; agents, connectors, policy (R16, D41)
    bootstrap/      one-shot first-start setup: migrations, Phoenix, each connector's setup (M41)
    connectors/     the connector registry: one module per tool, its settings, server and setup (R4);
                    mattermost/ is the chat connector: adapter, WebSocket intake, bots (R10)
    runs/           workers: saved state, resume, waits (M14)
    agents/         compiles a spec into a Pydantic AI agent with the platform checks (M32)
    tool_gateway/   MCP client, acting as the requester, repeat check (M4, S4, M15)
    model_gateway/  provider access, token accounting (M28)
    chat/           chat interface and its fake: intake, posts, approvals; signed buttons; sign-in (MS3, R10, R16)
    rundata/        run data as people read it, filtered by the reader (M13)
    policy/         policy engine, risk classes, approval decisions (M9, M10)
    identity/       principals, the accounts and directory protocols (M8, H4, D33, D38)
    audit/          audit log: writer and query module (S3)
    secrets/        secrets store (M12)
    events/         event format, intake, duplicate check (M19)
    jobs/           queue with a cap on parallel runs (M18)
    management/     loads specs and policies from agents/ (M41)
    db/             connection pool, migrations
    telemetry/      JSON logs, OpenTelemetry, redaction (D13)
    settings/       app settings from the environment
  tests/<module>/   one folder per module; shared fakes in tests/fakes/
```

## Deployment

**Decided (R12, [D39](ASSUMPTIONS.md#decided)).** One Compose file runs the platform: [deploy/compose.yaml](../deploy/compose.yaml), with its app, Postgres and one Arize Phoenix container ([M30](ASSUMPTIONS.md#delivery)), against tools that already run. A company fills in two env files and runs `docker compose up` ([H9](ASSUMPTIONS.md#high-confidence), [guide](../deploy/README.md)). The development stack, the root `docker-compose.yml`, is the same file with the development seed's settings and secrets ([dev/platform.env](../dev/platform.env), [dev/compose.env](../dev/compose.env)) and the seed's tools beside it ([dev/compose.yaml](../dev/compose.yaml)); one command, `scripts/up`, starts it.

```mermaid
flowchart LR
    subgraph deploy["deploy/compose.yaml"]
        I[platform-init] --> PX[phoenix] --> B[platform-bootstrap] --> A[platform-api] & W[platform-worker]
        PG[(postgres)]
    end
    S[".env: secrets"] -.-> B & W
    C["coworkers.env: settings"] -.-> B & A & W
    B -->|admin login: accounts, tokens, bots| T[The company's tools]
    A & W -->|as each requester| T
```

- **Decided (MS0):** five services, started in this order on every `up`:
  1. `platform-init` (one-shot) generates the secrets (the web console's cookie key among them) and creates the platform's database, its role and Phoenix's schema.
  2. `phoenix` starts.
  3. `platform-bootstrap` (one-shot, the app image) applies migrations, makes sure the app has a Phoenix key, and sets up each enabled connector: its shared account with a working credential in the secrets store, and for the chat connector each agent's bot and token, the approval URL, and, when the web console is on, its OAuth app (MS2, MS3, R4, [D41](ASSUMPTIONS.md#decided)). It waits for each tool itself.
  4. `platform-api` (127.0.0.1:8090 by default) and `platform-worker` start.

  Secrets sit in two volumes: `phoenix-secrets` for Phoenix and the bootstrap, and `platform-secrets` for the app. The api and worker never mount the first.
- **Decided (R12):** the settings every role reads come from `coworkers.env`; the secrets from `.env`, each interpolated only into the service that needs it: the LLM key into the worker, the tools' admin logins into the bootstrap ([D39](ASSUMPTIONS.md#decided)).
- **Decided:** the bootstrap sets the tools up with their admin login and only creates what's missing ([M41](ASSUMPTIONS.md#delivery)); after the first start the admin logins may be removed. What it makes in each tool: [docs/connectors/](connectors/README.md).
- **Decided (MS3):** one bot per agent, named in its spec, with its token in the secrets store ([H3](ASSUMPTIONS.md#high-confidence), answers AQ10). The `api` role holds each bot's intake and serves `POST /<connector>/actions` (today `/mattermost/actions`) for approval buttons (R10), and the web console at `/console` when `COWORKERS_CONSOLE_URL` is set ([D41](ASSUMPTIONS.md#decided)); the `worker` posts as the bots. Only the worker gets the LLM key.
- **Checked by** `scripts/test-layer deploy`: the deployment file as its own project, configured only by connector settings and credentials, against the seed's tools at their host URLs, answering a DM in chat.

## Verification

**Outline.** Module checks, layer checks and full gates, with fakes at the interfaces ([D17](ASSUMPTIONS.md#decided), [M36](ASSUMPTIONS.md#verification)–[M39](ASSUMPTIONS.md#verification)). What each check covers, per part: [EVALUATIONS.md](EVALUATIONS.md).
- **Decided:** ruff lints and formats, ty checks types ([M42](ASSUMPTIONS.md#verification)).
- **Decided (MS0):** pytest with pytest-asyncio for tests, import-linter for the layers ([M43](ASSUMPTIONS.md#delivery)). `scripts/check` runs the module checks, and the pre-commit hook runs it on staged files. `scripts/test-layer` runs layer checks against the running stack ([M39](ASSUMPTIONS.md#verification)). Usage: [AGENTS.md](../AGENTS.md#verifying-platform-code).
- **Decided (MS3):** `scripts/verify` runs the full gates: every module check, then every layer check, the end-to-end tests (`test-layer mattermost`: the tests' own api and worker with a scripted model, against the real Mattermost and Redmine) included; `--live` adds the real model.

## Open design questions

Decide each one by the milestone that needs it, record the answer in [ASSUMPTIONS.md](ASSUMPTIONS.md), and move it to the answered list below the table.

| ID | Question | Needed by |
|---|---|---|
| AQ17 | Which OpenAI models to benchmark; how they're reached (by default the Vercel gateway's OpenAI-format endpoint, since the per-machine switch only reaches Anthropic, [D20](ASSUMPTIONS.md#decided)); how many runs per case and the budget (answered for the old plan: 5 runs, $60; confirm in R17) | [R17](MILESTONES.md#r17-model-benchmarks-and-a-second-provider) |

Questions for the connector work (spec v2, settings layout, first admins without a dump) are listed under each milestone's *Decide first* in [MILESTONES.md](MILESTONES.md).

**Answered:** AQ1, the agent-loop framework: Pydantic AI ([M32](ASSUMPTIONS.md#delivery), [decision](decisions/agent-loop.md)). AQ2, the modules inside the core package: flat, one per component, in layers ([M43](ASSUMPTIONS.md#delivery)). AQ3, the tables and how state is saved: [Data and storage](#data-and-storage) and our own capability after every step ([M14](ASSUMPTIONS.md#execution)). AQ4, the event format: [Events](#events) ([M19](ASSUMPTIONS.md#triggers)). AQ5, the spec schema: [M2](ASSUMPTIONS.md#composition). AQ6, the policy rule format: [M9](ASSUMPTIONS.md#identity-and-policy). AQ7, the team lookup source: a directory connector, with the team file as the fallback (R11, [D33](ASSUMPTIONS.md#decided), [H4](ASSUMPTIONS.md#high-confidence)). AQ8, the MCP transport: in-process ([M4](ASSUMPTIONS.md#composition)). AQ9, the provider and models: Anthropic, with a three-entry model list ([M28](ASSUMPTIONS.md#observability-and-quality)). AQ10, the bots: one per agent, named in its spec, made by the bootstrap ([H3](ASSUMPTIONS.md#high-confidence)). AQ11, who posts to Mattermost: the chat adapter ([M43](ASSUMPTIONS.md#delivery)). AQ15, the tracing UI: Arize Phoenix ([M25](ASSUMPTIONS.md#observability-and-quality), [decision](decisions/tracing-ui.md)). AQ16, the eval tool: pydantic-evals through pytest ([M27](ASSUMPTIONS.md#observability-and-quality), [decision](decisions/eval-tool.md)).

**Dropped with their features:** AQ12, the Gitea config repo's layout ([D29](ASSUMPTIONS.md#decided)). AQ13, how spec PRs run evals ([F32](FUTURE_WORK.md#f32-eval-checks-on-spec-prs)). AQ14, the front-door bot's name ([F29](FUTURE_WORK.md#f29-delegation-and-a-front-door-bot)).
