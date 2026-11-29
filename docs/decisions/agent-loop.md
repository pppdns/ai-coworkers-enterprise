# Decision: Pydantic AI runs the agent loop

- **Status:** decided on 2026-11-28. Answers [AQ1](../ARCHITECTURE.md#open-design-questions).
- **Recorded in:** [M32](../ASSUMPTIONS.md#delivery). It changed [D7](../ASSUMPTIONS.md#decided), [M14](../ASSUMPTIONS.md#execution), [M15](../ASSUMPTIONS.md#execution) and [S3](../ASSUMPTIONS.md#simplifications).
- **Confidence:** high for the framework choice; medium for crash behaviour, until the MS1 tests exist.

"Agent" means a platform agent.

## Decision

- **Pydantic AI's `Agent` is the loop** for every platform agent. The platform doesn't write its own.
- **The platform's checks are Pydantic AI capabilities** around each model call and tool call, with policy outermost.
- **Runs save their conversation and resume from it.** They aren't replayed step by step from a journal.
- **Pydantic AI Harness is a source of single modules,** not a base to build on.

## Why

- **Exact replay was the only reason to own the loop,** and it's no longer required. Most runs are short, and long work is left to people.
- **The loop, provider access, the MCP client, approvals, YAML specs, traces and fake models already exist** in a maintained library. Writing them again would take most of the build time.
- **Policy can stay ours while the loop is theirs.** A capability wraps every tool call and can allow it, refuse it or ask for approval.
- **Durability can be added later as one capability** ([F1](../FUTURE_WORK.md#f1-temporal-for-durable-execution)), without changing agent definitions.

## What is reused, and what stays ours

| Area | From Pydantic AI | Ours |
|---|---|---|
| Loop, retries, timeouts, limits, cancelling | Core | Stopping runs by hand, deferred ([F35](../FUTURE_WORK.md#f35-stopping-runs-by-hand)) |
| Model access ([M28](../ASSUMPTIONS.md#observability-and-quality)) | Core: providers, fallback, thinking | The platform's key, accounting |
| Tools ([M4](../ASSUMPTIONS.md#composition)) | Core: MCP client, with the servers in-process and the requester in each call's metadata | The MCP servers; the check that a finished write isn't repeated ([M15](../ASSUMPTIONS.md#execution)) |
| Approvals ([M10](../ASSUMPTIONS.md#identity-and-policy)) | Core: the run ends with the pending calls and resumes from the stored conversation | The Mattermost card; who may approve |
| Permissions ([D4](../ASSUMPTIONS.md#decided), [M9](../ASSUMPTIONS.md#identity-and-policy)) | The hook around each tool call | The policy engine; acting as the requester |
| Untrusted content ([M22](../ASSUMPTIONS.md#guardrails)) | Core labels tool results as data, not instructions | The approval rule after untrusted reads; the audience check |
| Run state ([M14](../ASSUMPTIONS.md#execution)) | Core: the messages as JSON, and the hook after each step | Our tables, with a team and a requester on every row ([M13](../ASSUMPTIONS.md#identity-and-policy)), and the capability that saves to them |
| Specs ([M2](../ASSUMPTIONS.md#composition)) | Core: YAML specs that can name our capabilities | Our schema and compiler, with an allowlist |
| Traces ([M25](../ASSUMPTIONS.md#observability-and-quality)) | Core: OpenTelemetry spans, no vendor needed | Redaction before export; the Phoenix span processor ([tracing-ui.md](tracing-ui.md)) |
| Tests ([M37](../ASSUMPTIONS.md#verification)) | Core: `FunctionModel` as the scripted fake model | The fake chat interface, the Mattermost driver |
| Audit trail, queue, triggers, Mattermost | None | Ours |

## Harness modules to consider

Candidates, not decisions. Each is decided at the milestone that needs it, and recorded here then.

| Need | Harness module | Known limit |
|---|---|---|
| Secret redaction ([M24](../ASSUMPTIONS.md#guardrails)) | `guardrails` detectors | The ready-made tool-result guard handles text only; structured results need a small guard of our own |
| Skills ([M5](../ASSUMPTIONS.md#composition)) | `skills` | Loads from a directory, so the config repo must be synced to one. Instructions only |
| Notes, deferred ([F10](../FUTURE_WORK.md#f10-semantic-long-term-memory)) | `memory` | Records the source per file, not per note |
| Run limits ([M17](../ASSUMPTIONS.md#execution)) | `spend_limits` | Not used: core's `UsageLimits` covers limits per run. `spend_limits` is for budgets across runs, and checks before the next request, so parallel runs can overshoot |
| Long threads | `compaction`, `tool_output_limits` | Not checked yet |
| Injection alerts ([F25](../FUTURE_WORK.md#f25-prompt-injection-detector)) | `prompt_injection_defender` | Report-only by default. Pattern matching misses rephrased attacks, so it can't be the control |
| Coding backend ([F21](../FUTURE_WORK.md#f21-coding-agent-backends)) | `coder` in a sandbox | Needs code execution ([D14](../ASSUMPTIONS.md#decided)). Returns edited files, not a PR |

**Not used:**
- **The Postgres conversation and step stores.** They have no team or requester column, and the docs say row-level security breaks the conversation store.
- **`SubAgents`.** It can't be declared in a YAML spec. Delegation, when it's built ([F29](../FUTURE_WORK.md#f29-delegation-and-a-front-door-bot)), is a hand-written tool, which the Pydantic AI docs describe.
- **`Permissions`.** It covers file and shell rules for coding agents, not requesters and teams.
- **The model-based judges.** Their own docs call each "a filter, not a security boundary".

## Alternatives

- **A custom loop over our own journal.** It gives exact replay and one record of everything. Rejected: it repeats work a maintained library already does, and exact replay isn't needed.
- **LangGraph.** Its strengths are checkpointing and hand-built graphs. Rejected: every agent here is a YAML spec on one generic loop ([S6](../ASSUMPTIONS.md#simplifications)), so no per-agent graphs are written. It becomes the first choice if the platform moves to TypeScript.
- **LiteLLM as the model layer.** Not needed, because Pydantic AI covers the providers. The research notes also record two compromised PyPI releases of it in 2026 ([notes](../research/language-and-framework/notes/language_ecosystem.md)).
- **A durable engine from the start** (Temporal, DBOS, pgtask). Rejected for now: approvals don't need one, and engines fix agent and toolset names and complicate deploys.

## What was tested

Four throwaway scripts on Pydantic AI 2.77.0 and Harness 0.77.0, with a scripted model and a fake Redmine MCP server over HTTP. No real model, and no Mattermost. Scripts and full results: [research/pydantic-ai-loop/](../research/pydantic-ai-loop/README.md).

| Question | Result |
|---|---|
| Can one capability gate MCP tool calls by requester and risk? | Yes. A read ran, a destructive call was refused, a write asked for approval. The MCP server received the requester's name on each run |
| Can an approval resume in another process? | Yes. The stored conversation was 5 KB of JSON. A new agent resumed it with one model call, and the write ran once |
| Can a YAML spec name our own capabilities? | Yes, after an allowlist check. The model, the toolset and more capabilities were supplied per run |
| Do secrets stay out of the model and the traces? | Yes, on a plain OpenTelemetry exporter, with our own guard for structured results |
| What happens if the worker dies right after a write? | With only a saved conversation, the write ran twice. On pgtask no model call repeated, but the write still ran twice |

- **Added for MS1 and MS2** (spike 6, same versions): our own capability saved the messages after every step, and a killed run restarted with no repeated model call; an MCP server ran in-process and got the requester in each call's metadata. Details: [M14](../ASSUMPTIONS.md#execution), [M4](../ASSUMPTIONS.md#composition).
- **Consequence of the last row:** no option prevents a repeated write by itself, hence [M15](../ASSUMPTIONS.md#execution) and [F24](../FUTURE_WORK.md#f24-exactly-once-writes).
- **Not tested:** a real provider, streaming progress, the Harness stores for memory and budgets, delegation, Temporal and DBOS.
- **These checks became real tests** in MS1: resume, approvals that resume in another process, and repeated writes. MS2 adds policy and approval decisions.

## Risks

| Risk | Handling |
|---|---|
| A capability is ordered wrongly and policy is skipped | Policy is declared outermost, and a test fails if any tool runs without a policy decision |
| Frequent releases | Exact pins, bumped on purpose, with the MS1 and MS2 tests as the gate |
| Harness is 0.x and pins the exact core version | Few modules, each behind our spec compiler |
| A stored conversation fails to load after an upgrade | The docs promise older conversations still load; a test loads a stored fixture on every bump |
| A spec names a capability or MCP URL it shouldn't | Teams write our schema; the compiler only emits allowlisted capabilities |

The first round of research recommended the custom loop. It's kept, with a note on what no longer holds, in [research/language-and-framework/](../research/language-and-framework/report.md).

## When to revisit

- **A repeated model call after a crash becomes unacceptable:** add a durable engine ([F1](../FUTURE_WORK.md#f1-temporal-for-durable-execution)).
- **Teams need hand-written workflows per agent:** look at `pydantic-graph` first, then LangGraph.
- **The platform moves to TypeScript:** Pydantic AI has no TypeScript version, so the loop changes with the language.
