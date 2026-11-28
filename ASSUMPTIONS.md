# Assumptions and open questions

The task statement ([TAKEHOME_TASK.md](TAKEHOME_TASK.md)) is a single paragraph. This document records how I interpret it before designing anything: what I'm treating as given, how sure I am of each point, and the few questions whose answers would change the scope or direction.

Each assumption has an ID so the design doc and decision records can refer to it. Until an open question is answered, the default listed with it applies.

**Confidence levels**

| Level | Meaning |
|---|---|
| **Decided** | Requirements I'm committing to as the design brief. These are my calls, not things I inferred. |
| **High** | Strongly implied by the task statement or the provided environment. |
| **Medium** | The standard choice for a production, company-wide agent platform. Cheap to revise. |
| **Low** | A guess where being wrong changes a lot of work. Each one is tied to an open question. |

---

## What the environment shows

These are facts from the seed data. The assumptions below rely on them.

- **Four connected systems:**
  - Mattermost: about 3,000 users, 322 channels, about 2,000 posts.
  - Gitea: 40 repos, 29 PRs, 42 teams.
  - Redmine: 652 tickets in 8 projects.
  - BookStack: about 90 pages, including runbooks, a service catalog, policies, and a "People Ops – Confidential" book.
- **The systems link to each other:** chat messages link to tickets, PRs and wiki pages, and tickets quote the chat messages they came from.
- **Only 2 Mattermost teams** (Foo Corp, Foo Labs). The organisation's actual teams appear as about 300 `Team …` channels, in each user's job-title field, and as Gitea teams.
- **17 private channels,** including Payroll, HR Cases, Exec Private, Security Private, and the Legal channels.
- **The messages contain ready-made problems for agents:**
  - Unclear or outdated ownership ("the service catalog says team-platform-legacy but I don't think that team exists").
  - PRs waiting on review for 12 days.
  - Access requests stuck for 48 days.
  - Questions the wiki already answers.
  - Chat requests that get turned into tickets.
- **No custom bots, webhooks or slash commands yet.** Only the Playbooks and Calls bots exist.
- **The environment is local-only and offline:** everything binds to localhost, Gitea runs in offline mode, and telemetry is off.

---

## Decided

- **D1. A production-grade platform for agents, built to be extended and combined.** Not a single bot. Any team can set up and run its own agents.
- **D2. Human approval** for actions above a risk threshold. Approvals happen inside the conversation.
- **D3. An append-only audit trail** of every action: who did it, on whose behalf, the policy decision, and the approval.
- **D4. Strict permission enforcement.** An agent never lets a user reach anything they couldn't access directly. No raising your own privileges through an agent.
- **D5. Serves people with different technical skills and scopes of work.** Non-technical staff configure agents from templates. Engineers write specs, tools and skills.
- **D6. Platform capabilities:**
  - guardrails, evals and tracing
  - cost and latency tracking
  - durable memory
  - MCP support, skills, RAG and tools
- **D7. Resilience:** retries, durable runs that survive crashes, idempotent side effects, and explicit error handling.
- **D8. Policy-as-code permissions based on teams,** extensible and flexible.
- **D9. Progress is visible to the user** while a run is in progress.
- **D10. Agents can be started by events and by people.**
- **D11. Risky tools run in a sandbox.** How strongly isolated is still open ([Q3](#q3-writing-and-running-code)).
- **D12. API keys and credentials are kept separate** per team and per agent.
- **D13. Highly sensitive values are masked in traces, logs and the audit log.**
  - **Masked:** credentials and secrets (API keys, tokens, passwords, private keys, connection strings, session cookies, auth headers), plus payment card numbers, bank account numbers and government IDs.
  - **Not masked:** emails, usernames, user IDs, prompts and model outputs. Debugging and evals need them.
  - **Where:** redaction runs inside the process, in the tracing and logging pipeline, before anything is exported. It covers span attributes, events, tool arguments and tool results.
  - **How values are found:** by known field names (`authorization`, `api_key`, `password`, …), by known secret formats, and by exact match against values held in the secrets store.
  - **Replacement:** a typed marker (`[REDACTED:api_key]`) with a short hash, so the same value can still be traced across spans without being revealed.

---

## High confidence

- **H1. Mattermost is where people mainly work with agents.** Ways in:
  - @mentions in channels and threads
  - DMs
  - slash commands for setting up and managing agents
  - message actions ("send to agent")
  - interactive buttons for approvals

  *Basis:* "Company foo is running its business on Mattermost."
- **H2. People can also start agents from Gitea and Redmine,** by assigning a ticket to an agent or asking an agent to review a PR. Every entry point produces the same event format. *Basis:* agents are meant to act as coworkers, and the seed data links all four systems.
- **H3. Each agent has its own identity:** a bot account in Mattermost and a user account in Gitea and Redmine. An agent only listens in channels it has been added to. Adding it is how a team opts in, and removing it revokes access.
- **H4. "Team" means a unit of the organisation, not a Mattermost team.** A pluggable lookup works out team membership from channel membership, Gitea teams, or the job-title field.
- **H5. Gitea, Redmine and BookStack are in scope,** both as tools and as knowledge sources. *Basis:* the data links them together throughout.
- **H6. The restricted content is a deliberate test of permission handling.** That covers Payroll, HR Cases, Exec, Legal, Security Private and People Ops – Confidential, and it should appear in the evals.
- **H7. The problems in the seed data are the target use cases:**
  - finding owners
  - chasing stale reviews and stuck requests
  - answering questions from the wiki
  - turning chat into tickets
- **H8. The person who triggers a run is its principal.** Their permissions limit what the agent may read. The audience of the channel being posted to limits what it may say there. A private answer goes to DM instead of the channel.
- **H9. A reviewer can start everything with one command** on top of the provided `docker compose` environment.
- **H10. Trade-offs, design decisions and what would differ in production must be documented.** The task asks for this explicitly.

---

## Medium confidence (standard choices for a production platform)

### Composition

- **M1. The management side is separate from the execution side.** One part holds the agent registry, configuration, policies, tool catalog and versions. The other part executes runs.
- **M2. An agent is a declarative, versioned spec.** It lists the model, instructions, skills, tools and MCP servers, triggers, policies, budgets and memory scopes.
  - Every run records which spec version it used.
  - Engineers keep specs in a Gitea repo (configuration managed through git).
  - Non-technical staff create specs from templates in Mattermost.
- **M3. Every capability sits behind an interface:** LLM provider, tool, memory, retriever, sandbox, policy engine, and chat interface. Adding one means writing an adapter and configuring it, not changing the core.
- **M4. MCP is the only tool protocol.** The Gitea, Redmine, BookStack and Mattermost integrations are built as MCP servers, and every tool call goes through one tool gateway.
- **M5. Skills are versioned packages in a shared registry** (instructions, optional tool bindings, supporting files). They load only when needed.
- **M6. Agents can delegate to other agents,** either by calling one as a tool or by handing off. A sub-agent never gets more permissions than the agent that called it.
- **M7. Teams can't add arbitrary MCP servers yet.** Custom tools go through review into an approved catalog and run in the sandbox. Teams can add their own instructions and skills freely.

### Identity and policy

- **M8. Effective permissions are the overlap of three sets:**
  - what the agent is granted
  - what the person who started the run can do
  - what team policy allows

  For event-triggered runs, the agent's owning team stands in for the person.
- **M9. A policy engine with policies stored as code** (OPA or Cedar style).
  - Nothing is allowed unless a policy allows it.
  - Policies stack in layers: company, then team, then agent.
  - Every tool call gets one of three answers: *allow*, *deny*, or *needs approval*.
- **M10. Each tool has a risk class:** read, reversible write, irreversible write, or external. The risk class decides when approval is needed. Policy also says who approves (the requester, the team lead, or the owner of the resource).
- **M11. Permissions are checked against the source system when a tool is called.** The platform's copy of each system's permissions is never the source of truth.
- **M12. Credentials live in a secrets store.** The tool gateway adds them on the server side, so they never appear in prompts, the sandbox, or logs.
- **M13. The team is the unit of isolation in the database.** Postgres row-level security filters every row by team. Quotas, budgets, LLM keys and policies are all set per team.

### Execution

- **M14. Runs execute durably.** Every LLM call and tool call is saved as a step in Postgres. A run resumes where it stopped after a crash, and a wait for approval can last days. In production this would move to Temporal.
- **M15. Every action with side effects has an idempotency key** made from the run ID and step ID. Duplicate incoming events are dropped.
- **M16. Errors are sorted into retryable and non-retryable.**
  - Retryable errors retry with increasing, randomised delays.
  - Each integration has a circuit breaker, so a failing system is paused rather than retried endlessly.
  - If the LLM provider fails, the run falls back to another one.
- **M17. Each run has hard limits** on steps, tokens, cost and time. Runs can be stopped individually, per agent, or all at once.
- **M18. Work is queued per team, with fairness and rate limits,** so one team can't starve the others.

### Triggers

- **M19. Every trigger produces the same event format,** whether it's a mention, DM, slash command, schedule, webhook or channel event. Agent specs declare their triggers and filters. Events from passive listening pass a cheap filter (rules or a small model) before they reach an LLM.

### Memory and knowledge

- **M20. Memory comes in layers:**
  - the run's working state
  - the thread
  - the agent's long-term memory
  - knowledge shared by the team

  Every memory item carries its scope, its permissions and where it came from, and can be inspected and deleted.
- **M21. RAG runs on pgvector in the existing Postgres.**
  - Each source has a connector that updates through webhooks and runs a periodic full check.
  - Every document stores its permission list. Results are filtered when searched and checked again when returned.
  - Search combines keywords and vectors, and answers must cite their sources.

### Guardrails

- **M22. Everything read from outside is untrusted:** tool output, retrieved documents and messages. Once a run has read untrusted content, risky actions need approval. The danger is one run that combines private data, untrusted input and a way to send data out.
- **M23. Output is checked against its audience.** Content is never posted where the audience is wider than the audience of its source.
- **M24. Secrets and personal data are redacted** on the way into the model and on the way out. This is a separate step from the trace redaction in [D13](#decided).

### Observability and quality

- **M25. Tracing uses OpenTelemetry,** with its conventions for LLM calls. Cost and latency are broken down by team, agent and user. There are budget alerts and hard stops.
  - **Access to traces is restricted.** Traces keep prompts and outputs ([D13](#decided)), so a trace can contain restricted content, such as a Payroll answer. A trace is visible only to the run's team and to platform admins, and every trace view is audit-logged.
- **M26. The audit log is separate from tracing** and is never sampled.
- **M27. Evals:**
  - Each agent has a test suite (fixed test cases, rule-based checks, an LLM grader).
  - A spec change only goes through if the suite passes in CI.
  - Red-team tests try to leak restricted seed content.
  - Grading samples of live runs is covered in the design only.
- **M28. All model calls go through one model gateway.** It handles the provider abstraction, routing between cheap and strong models, caching, fallback, per-team keys and token accounting.

### Delivery

- **M29. The platform runs as an external service** that uses Mattermost's REST and WebSocket APIs, not as a Mattermost plugin. Mattermost's own Agents plugin is considered and documented as an alternative.
- **M30. Postgres is the main data store,** since it's already in the environment. New infrastructure is kept to a minimum.
- **M31. A thin web console** for runs, traces, approvals and admin.
- **M32. No stack is mandated.** I choose the language and libraries (TypeScript or Python, to be decided).
- **M33. Delivery is a thin end-to-end slice with every interface defined:**
  - **Fully built:** permissions, policy, durability, approvals, audit, tracing and evals.
  - **Thin versions:** RAG, memory, skills, the sandbox, and the scheduled and webhook triggers.
  - **Design doc only:** Temporal, stronger sandbox tiers, staged rollouts, and a secrets vault.

  Depends on [Q1](#q1-what-is-being-evaluated).

---

## Low confidence (each tied to an open question)

- **L1. The evaluation values design and judgment as much as working code,** so a thin slice with documented extensions is acceptable. See [Q1](#q1-what-is-being-evaluated).
- **L2. Sending Foo's internal data to a hosted LLM API is acceptable,** and the reviewer supplies their own key. See [Q2](#q2-llm-provider-and-data-policy).
- **L3. Agents change code only by opening PRs through the Gitea API,** and run no code in this build. Only the Docker sandbox tier is built. See [Q3](#q3-writing-and-running-code).
- **L4. I may change the environment:** add services to `docker-compose.yml`, install Mattermost plugins, and create bot accounts and tokens with the admin logins. See [Q4](#q4-changing-the-environment).
- **L5. "A full working day" is a guideline,** and running slightly over is fine if documented. See [Q5](#q5-logistics).

---

## Open questions

These would change the scope or direction. Everything not listed here is covered by the assumptions above, which can be corrected at any time.

### Q1. What is being evaluated?

What weighs most: architecture and trade-offs, a working end-to-end slice, or code quality and tests? Will you run it locally, watch a recorded demo, or go through it with me live?

- **Why it matters:** the platform described above is far bigger than one day. The answer decides how the time splits between building and documenting.
- **Default:** [L1](#low-confidence-each-tied-to-an-open-question), [M33](#delivery).

### Q2. LLM provider and data policy

Can Foo's internal data be sent to an external LLM API, or must it stay on-premises? Is there a preferred provider? Who provides the API key or budget?

- **Why it matters:** the answer decides between a hosted API and self-hosted models (with capacity and quality trade-offs), and how a reviewer runs the submission.
- **Default:** [L2](#low-confidence-each-tied-to-an-open-question). A hosted API behind a provider-neutral gateway, configured with the reviewer's key.

### Q3. Writing and running code

Should agents be able to change code by opening PRs? Should they ever run code, for example running tests or a shell in a cloned repo?

- **Why it matters:** code changes through PRs need almost no new infrastructure. Running code needs a full sandbox: a throwaway container or microVM per task, no secrets inside, and outbound network blocked.
- **Default:** [L3](#low-confidence-each-tied-to-an-open-question).

### Q4. Changing the environment

May I add services to the provided docker-compose setup (for example a vector store, queue or workflow engine), install Mattermost plugins, and create bot accounts and tokens with the admin logins?

- **Why it matters:** the answer decides which infrastructure I can use, and whether a Mattermost plugin is an option at all.
- **Default:** [L4](#low-confidence-each-tied-to-an-open-question).

### Q5. Logistics

- Is "a full working day" a guideline or a hard limit?
- What's the deadline?
- How should I submit (Git repo, zip, PR)?
- Should I include my AI-assistance transcripts?
- **Default:** [L5](#low-confidence-each-tied-to-an-open-question).

### Optional: ask only if the email has room

- **Q6. Stakeholder role.** Can I treat you as Foo's product owner for follow-up questions?
- **Q7. Coworker or assistant.** Should agents be persistent coworkers (assignable to work, with memory and long-running tasks) or assistants you call on demand? *Default:* coworkers ([H2](#high-confidence), [H3](#high-confidence), [M14](#execution)).
- **Q8. Team-owned or company-wide agents.** Should agents belong to one team, serve the whole company (an IT helpdesk agent, for example), or both? *Default:* team-owned first ([H4](#high-confidence), [M13](#identity-and-policy)). Company-wide agents use the same model with a company-level policy layer.
- **Q9. Build or extend.** Is extending Mattermost's Agents plugin or Playbooks preferred over a separate platform? *Default:* a separate platform ([M29](#delivery)).
