# Durable, policy-checked agent loops: patterns, engines, frameworks and harnesses (as of 2026-11-28)

Scope note: research done on 2026-11-28 with about 25 search/fetch calls. Items marked **(not re-fetched)** come from well-known primary sources I didn't reopen this session; the report writer should treat them as lower-confidence than fetched items. Dates are given where the source states them.

## Q1. Durable execution semantics for LLM agents: what Temporal, DBOS, Restate, Inngest and LangGraph each guarantee

### Takeaway
Every engine uses the same core model: the loop's orchestration code is deterministic, and each nondeterministic unit (model call, tool call) is journaled as an activity or step. On recovery the engine replays recorded results and **retries the unit that was in flight, so side effects are at-least-once**. "Exactly-once" holds only for the journal record, or for DB transactions in the same Postgres (DBOS). External writes still need idempotency keys. LangGraph is the outlier: it checkpoints state at node or "super-step" boundaries and re-runs the interrupted node from its start, so any code before an `interrupt()` runs again.

### Cited Findings
**Common model (cross-engine)**
- Pydantic AI's durable-execution overview sums up the model it shares with nine engines: "Each engine journals model requests and the tool calls it wraps as durable units (activities, steps, or tasks). A restarted run replays completed units from the journal and retries the one in flight." The page doesn't discuss idempotency, so side effects in an interrupted unit can run again — [Pydantic AI durable execution overview](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/)
- Supported engines listed there: Temporal (`TemporalDurability`), DBOS (`DBOSDurability`), Prefect, Restate (`RestateAgent`), AWS Lambda, Absurd, pgtask, Azure Durable Task (the last four ship in `pydantic-ai-harness`), and Apache Airflow. Temporal, DBOS, Prefect, Restate and AWS Lambda are co-maintained with the vendors. Rule: "one engine per agent" — [Pydantic AI durable execution overview](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/)
- Pydantic AI separates "durability" from "storage": saving, resuming and forking runs is `StepPersistence` in Pydantic AI Harness, not the engines' job. A tool marked `durable=False` re-runs in workflow code on every replay and must have "no I/O, clock or randomness of its own". Changing a tool's placement on a deployed agent "can break or diverge runs already in flight, except on DBOS" — [Pydantic AI durable execution overview](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/)

**Temporal**
- In the Temporal + OpenAI Agents SDK integration, "the agent loop, tool selection, and handoffs" run inside the Workflow and model calls run as Activities. It started as a public preview in July 2025 and became GA for the Python SDK on **March 23, 2026**. The package is `temporalio-openai-agents` (Python ≥3.10 per the docs, ≥3.11 per a cookbook page, so the two conflict) and needs Temporal Python SDK ≥1.33.0. There's a TypeScript package `@temporalio/openai-agents` — [Temporal docs: OpenAI Agents SDK integration](https://docs.temporal.io/develop/python/integrations/openai-agents); [Temporal blog announcement](https://temporal.io/blog/announcing-openai-agents-sdk-integration); [Temporal cookbook](https://docs.temporal.io/ai-cookbook/openai-agents-sdk-python)
- `activity_as_tool` builds OpenAI tool schemas from Activity signatures. "Temporal's durability does not extend to MCP servers, which run independently of the Workflow", so each MCP operation runs as an Activity instead — [Temporal docs](https://docs.temporal.io/develop/python/integrations/openai-agents)
- An April 2026 Temporal post covers running OpenAI "sandbox agents" as durable workflows, with sandbox operations as activities — [Temporal blog: agentic sandboxes](https://temporal.io/blog/introducing-temporal-and-agentic-sandboxes-openai-agents-sdk)
- Temporal also has a Vercel AI SDK integration — [Temporal blog: AI SDK by Vercel](https://temporal.io/blog/building-durable-agents-with-temporal-and-ai-sdk-by-vercel)
- General Temporal semantics **(not re-fetched)**: workflow code must be deterministic and is replayed from the event history; activities are at-least-once and should be idempotent; code changes to in-flight workflows need patching/versioning — [Temporal docs: workflows](https://docs.temporal.io/workflows)

**DBOS** (details in Q2)
- "Steps are tried at least once but are never re-executed after they complete"; transactions "commit exactly once"; a workflow ID is an idempotency key — [DBOS workflow tutorial](https://docs.dbos.dev/python/tutorials/workflow-tutorial)

**Restate**
- Restate journals the results of intermediate steps and recovers "from the last completed step". It says it is "independent and orthogonal to any agent SDK", and claims "we also get idempotency for free" plus "end-to-end idempotency" for multi-agent calls. It doesn't name a delivery semantic. Human approval is a durable promise the agent awaits while suspended ("you pay for active work, not the wait time"). Limitation: parallel tool calls aren't supported out of the box "because of non-deterministic replay". Post dated **June 19, 2025** — [Restate blog: durable AI loops](https://restate.dev/blog/durable-ai-loops-fault-tolerance-across-frameworks-and-without-handcuffs)
- Integrations: Vercel AI SDK (`durableCalls` middleware for LLM calls, Context actions for tool side effects; Nov 13, 2025) and the OpenAI Agents SDK (native `DurableRunner`, Jan 2026). The journal doubles as an audit and debugging UI — [Restate blog: Vercel + Restate](https://restate.dev/blog/building-durable-agents-with-vercel-and-restate); [Restate blog: OpenAI SDK](https://restate.dev/blog/durable-orchestration-for-ai-agents-with-restate-and-openai-sdk); [Restate AI docs](https://docs.restate.dev/ai/patterns/durable-agents.md)
- Restate runs a separate server ("Restate Server: sits in front of your agents") — [Restate tour: AI agents](https://docs.restate.dev/tour/ai-agents)

**Inngest**
- AgentKit model calls go through `step.ai`, which retries and caches model results durably. `step.ai.infer()` offloads inference to Inngest's infrastructure and pauses the function until it finishes. `step.ai.wrap()` wraps other SDKs. Human-in-the-loop uses `step.waitForEvent`. Inngest argues you need only three primitives, starting with `step.run()` — [Inngest docs: AI inference](https://www.inngest.com/docs/features/inngest-functions/steps-workflows/step-ai-orchestration?ref=ai); [Inngest blog: durable steps](https://www.inngest.com/blog/ai-agents-inngest-durable-steps); [Inngest durable agents](https://www.inngest.com/docs/learn/durable-agents)
- The deepest durability features require Inngest in the execution path (an Inngest server or cloud) — [PromptLayer glossary (secondary)](https://www.promptlayer.com/glossary/inngest-agent-kit)

**LangGraph**
- Durable execution is on whenever a checkpointer is configured. Docs recommend wrapping nondeterministic or side-effecting operations in `task`s, one per side effect, so a resume restores completed task results instead of recomputing them. A task interrupted mid-run isn't cached and may run again. Code before `interrupt()` re-runs on resume (the docs' example is a duplicate DB insert) — [LangGraph durable execution concepts](https://langchain-ai.github.io/langgraph/concepts/durable_execution) (summarized via search; the current docs.langchain.com page returned 404 or only an overview when fetched)
- Durability modes `"exit" | "async" | "sync"` control when checkpoints are written **(not re-fetched; introduced around LangGraph v0.6, mid-2025)** — [LangGraph durable execution concepts](https://langchain-ai.github.io/langgraph/concepts/durable_execution)
- Checkpointers persist thread state for "conversation continuity, human-in-the-loop workflows, time travel, and fault tolerance". `InMemorySaver` loses everything on restart, so use `PostgresSaver` in production. Postgres `thread_id` must be under 255 characters. Checkpoints pile up and need pruning. Subgraphs keep their own checkpoint namespaces — [LangGraph persistence docs](https://docs.langchain.com/oss/python/langgraph/durable-execution.md); [JS persistence](https://docs.langchain.com/oss/javascript/langgraph/durable-execution.md)
- Practitioner reports: "your LangGraph node runs twice after interrupt — that's by design", and task-level caching can silently fail on the LangGraph API server and re-execute tasks (single anecdotal source) — [levelup.gitconnected](https://levelup.gitconnected.com/your-langgraph-node-runs-twice-after-interrupt-thats-by-design-99ad00fc48ef); [dev.to](https://dev.to/rigby_/langgraph-hitl-the-task-caching-gotcha-that-cost-me-3-days-1g0j)
- Temporal wrapping LangGraph is a known pattern — [DZone: recoverable LangGraph agent with Temporal](https://dzone.com/articles/recoverable-langgraph-agent-temporal)

### Inferences
- No engine removes the need for the planned idempotency key per side effect (run ID + step ID). Every engine retries the in-flight unit, so the tool gateway must dedupe writes, or check-then-write against the target system.
- The **outbox pattern** only fits writes to our own Postgres, where journal step and outbox row commit in one transaction (DBOS "transactions" do this natively). For Gitea, Redmine and Mattermost writes, the realistic pattern is: journal the intent with its key, then call with the key, then journal the result. On recovery, look up by key before retrying (for example, search for a marker in the issue or comment) where the target API has no idempotency-key header.
- Replay-based engines (Temporal, DBOS, Restate, Inngest) need the orchestration code to be **deterministic across deploys**. Runs that wait days for approval will span deploys, so code versioning or patching becomes a real cost. LangGraph's and our own "resume from state" approach avoids code-replay determinism but re-runs partial nodes.
- An LLM loop's control state is mostly *data* (message history plus pending tool calls). That makes "rebuild state from the journal and continue", a stateless reducer, simpler and more deploy-tolerant than replaying code.

### Gaps
- I couldn't fetch the current LangGraph durable-execution page, so durability modes aren't verified this session.
- No primary statement found of Restate's exact delivery semantics for `ctx.run` side effects.
- Whether any engine exposes an idempotency key per step to user code natively. Temporal's activity ID plus workflow ID and DBOS's workflow ID plus function ID can be used for this, but I didn't verify the API names this session.

## Q2. DBOS specifically: journal and replay on your own Postgres, queues, long waits, maturity, license; fit with our own journal and RLS

### Takeaway
DBOS gives journal-and-replay of steps "for free" as a library on your Postgres: a `workflow_status` row per run and an `operation_outputs` row per completed step. Recovery re-runs the workflow function and substitutes recorded step outputs. It also has durable sleep, `send`/`recv`, events, queues, timeouts, forking, and first-party Pydantic AI and OpenAI Agents SDK integrations. It is MIT-licensed; Conductor (the management plane) and suspend mode are proprietary or Enterprise. The catch for this project: DBOS's journal lives in its own `dbos` schema and isn't our append-only domain journal, so we'd run two journals. RLS and multi-tenancy over DBOS tables aren't addressed in its docs.

### Cited Findings
- `workflow_status` has one row per workflow execution (ID, function name, status, serialized inputs, outcome). `operation_outputs` has one row per completed step (workflow ID, step ID, step name, output or error). Recovery "re-runs the workflow function with its saved inputs and returns each step's saved output instead of re-executing it" and needs determinism. Operators use SQL and `list_workflows`, `list_workflow_steps` and `fork_workflow` to find and restart failed runs from a step ("~6 lines of code"). Post by Peter Kraft and Qian Li, **April 28, 2025** — [DBOS blog: Why your workflows should be Postgres rows](https://www.dbos.dev/blog/why-workflows-should-be-postgres-rows)
- Tables live in a `dbos` schema (`dbos.workflow_status`, `dbos.operation_outputs`) in a "system database". The schema name is configurable but can't change after creation — [DBOS FAQ](https://docs.dbos.dev/faq); [DBOS system tables](https://docs.dbos.dev/explanations/system-tables)
- Workflow status starts PENDING, step outputs go to `operation_outputs`, and the final status is SUCCESS or ERROR — [Supabase blog: durable workflows in Postgres with DBOS](https://supabase.com/blog/durable-workflows-in-postgres-dbos)
- Determinism: "a workflow function must be deterministic". Nondeterminism goes in steps, and a mismatch raises `DBOSStepNondeterminismError`. "Steps are tried at least once but are never re-executed after they complete." Transactions "commit exactly once". Workflow IDs "must be globally unique" and act as idempotency keys (`workflow_id_reuse_policy="reject"` makes reuse an error). Durable sleep stores the wakeup time in the DB. Durable start-to-completion timeouts cancel children, and cancellation takes effect at the next step boundary. `DBOS.recv(topic, timeout)` waits for messages. An uncaught exception ends the workflow as ERROR and it is not recovered — [DBOS Python workflow tutorial](https://docs.dbos.dev/python/tutorials/workflow-tutorial)
- **Suspension is an Enterprise feature**: with `suspend_mode`, `suspend=True` on sleep, recv or get_result frees resources while waiting. Without it, a waiting workflow presumably keeps holding its resources (inferred, not stated) — [DBOS workflow tutorial](https://docs.dbos.dev/python/tutorials/workflow-tutorial)
- License: DBOS Transact is MIT (Python, TypeScript, Go, Java). Transact Enterprise is a commercial extension. Self-hosted Conductor is proprietary — [InfoQ, Nov 2025](https://www.infoq.com/news/2025/11/database-backed-workflow); [pkg.go.dev DBOS Go (MIT)](https://pkg.go.dev/github.com/dbos-inc/dbos-transact-golang@v0.6.0/dbos)
- The workflow-status schema changed in a **March 2026** release ("upgrade to the latest version… to access the updated workflow status schema") — [DBOS product enhancements March 2026](https://dbos.dev/blog/dbos-new-features-march-2026)
- Pydantic AI integration: `DBOSDurability` capability (current). `DBOSAgent` is the original wrapper and "will be removed in v3". The agent loop runs as a workflow, and model requests and MCP calls run as steps. Custom tool functions are **not** wrapped automatically: add `@DBOS.step` to I/O tools, and don't step-decorate tools that enqueue or start workflows. Postgres is recommended for production (the examples use SQLite). Agents need unique names and must be registered before `DBOS.launch()` for recovery — [DBOS docs: Pydantic AI](https://docs.dbos.dev/integrations/pydantic-ai); [Pydantic AI docs: DBOS](https://pydantic.dev/docs/ai/integrations/durable_execution/dbos/); [Pydantic blog: Pydantic AI + DBOS](https://pydantic.dev/articles/pydantic-ai-dbos)
- OpenAI Agents SDK integration: `pip install dbos dbos-openai-agents`. `DBOSRunner.run` and `run_sync` are drop-in replacements for `Runner.run`, and tools and guardrails get `@DBOS.step` — [PyPI dbos-openai-agents](https://pypi.org/project/dbos-openai-agents/); [DBOS docs: OpenAI Agents](https://docs.dbos.dev/integrations/openai-agents)
- DBOS lists integrations with Pydantic AI, OpenAI Agents SDK, Vercel AI SDK, LlamaIndex and Google ADK — [DBOS AI quickstart](https://docs.dbos.dev/ai/ai-quickstart); [dbos.dev](https://dbos.dev)
- Queues, `set_event`/`get_event`, `send`, application versioning and forking exist **(not re-fetched; their API pages weren't opened this session)** — [DBOS docs index](https://docs.dbos.dev/llms.txt)

### Inferences
- **Does DBOS give journal and replay for free?** Yes, for step outputs. Our platform journal, though, also needs *domain* records: policy decisions with their inputs, approvals, redacted tool I/O, token accounting and the requesting user. Options: (1) write our journal rows inside DBOS steps, or as DBOS transactions on the same Postgres for exactly-once journal writes, and treat DBOS tables as the engine's private replay cache; or (2) skip DBOS and make our journal the replay source. Option (1) means two sources of truth that can diverge on a bug or a manual `fork_workflow`.
- **RLS:** DBOS tables serialize inputs and outputs, including model responses that may contain restricted Gitea or Redmine content, into a schema our RLS policies don't cover by default. Secrets would need redacting before they become step outputs (D13). The docs don't address this, so it's a design task.
- **Long waits:** durable sleep and `recv` cover approval waits. Without Enterprise suspend mode the process-level cost of thousands of waiting runs is unclear. Days-long waits across deploys need DBOS application versioning (recovery is routed to matching code versions), which wasn't verified this session.
- **Maturity:** MIT core, four language SDKs, first-party integrations with the main agent frameworks, and a schema still evolving in 2026. Reasonable for a first build; the main lock-in is the operational tooling (Conductor), which is proprietary.

### Gaps
- Whether DBOS queues use `FOR UPDATE SKIP LOCKED` and LISTEN/NOTIFY internally. Not confirmed this session.
- DBOS's behaviour for in-flight workflows across code upgrades (version pinning) and how it would interact with runs waiting days.
- Any DBOS guidance on RLS, multi-tenant isolation or encryption of step outputs.
- Production-scale references for DBOS. The "1M+ workflows/sec on sharded Postgres" claim is a site teaser from another post and wasn't verified.

## Q3. What a "harness" means in 2025–2026, its typical parts, and which a chat-based coworker needs vs which assume code execution or a filesystem

### Takeaway
By 2026 "harness" means everything around the model: prompts, tools and MCP, the loop, context management, state, hooks and middleware, sub-agents, skills, sandbox. LangChain puts it as "Agent = Model + Harness". Coding-oriented harnesses (Claude Code and Agent SDK, Codex, DeepAgents) treat the **filesystem and a bash or sandbox tool as foundational**, and memory, tool-output offloading, plan files and long-horizon "Ralph loops" are built on them. A chat coworker with no code execution (D14) can reuse the non-filesystem parts: todo or plan state, sub-agents, compaction, skills via progressive disclosure, hooks, and human-in-the-loop. It should store "files" as rows in a virtual store, not real disk.

### Cited Findings
- "The Anatomy of an Agent Harness" (Vivek Trivedy, LangChain, **March 10, 2026**): a harness is "every piece of code, configuration, and execution logic that isn't the model itself". The components it names:
  - system prompts; tools, skills and MCP servers
  - bundled filesystem, sandbox and browser; a bash tool
  - orchestration: sub-agents, handoffs, model routing
  - hooks and middleware for compaction, continuation and lint checks
  - memory files (AGENTS.md)
  - context management: compaction, tool-call offloading, skills via progressive disclosure
  - long-horizon support: plan files, self-verification, Ralph loops, git

  Quotes: "The filesystem is arguably the most foundational harness primitive", "Harnesses ship with a bash tool so models can solve problems autonomously by writing & executing code", and "For memory, the filesystem is again a core primitive" — [LangChain blog: anatomy of an agent harness](https://langchain.com/blog/the-anatomy-of-an-agent-harness)
- Deep Agents is "a more opinionated harness on top of create_agent", bundling filesystem, sub-agents, context management and skills. It is "batteries included… built entirely on create_agent, with a stack of middleware". LangChain ships prebuilt middleware for "summarization, retries, and PII redaction" — [Deep Agents harness docs](https://docs.langchain.com/oss/javascript/deepagents/harness); [LangChain blog: middleware customizes your harness](https://www.langchain.com/blog/how-middleware-lets-you-customize-your-agent-harness); [Deep Agents vs LangChain vs LangGraph](https://langchain.com/blog/deep-agents-vs-langchain-vs-langgraph)
- Deep Agents tools **(not re-fetched)**: `write_todos` for planning; `ls`/`read_file`/`write_file`/`edit_file` over pluggable "backends", including a state-backed *virtual* filesystem kept in graph state, a store-backed one and a real-disk one; a `task` tool for sub-agents — [deepagents GitHub](https://github.com/langchain-ai/deepagents); [deepagents reference](https://reference.langchain.com/python/deepagents/)
- Pydantic AI Harness ("the batteries for your Pydantic AI agent", PyPI 0.14–0.16) includes `StepPersistence` (a message-history snapshot "at each settled tool-call boundary" for continue and fork), compaction strategies, `ConversationSearch`, memory, media, and durability adapters (AWS Lambda, Absurd, pgtask, Azure Durable Task) — [Pydantic AI Harness: step persistence](https://pydantic.dev/docs/ai/harness/step-persistence/); [harness compaction](https://pydantic.dev/docs/ai/harness/compaction/); [conversation search](https://pydantic.dev/docs/ai/harness/conversation-search/); [harness memory](https://pydantic.dev/docs/ai/harness/memory/); [PyPI pydantic-ai-harness](https://pypi.org/project/pydantic-ai-harness/0.16.0/)
- Origin of the term: DataCamp says "harness engineering" spread after a **February 2026** post by Mitchell Hashimoto. A preprint says Anthropic uses "agent harness (or scaffold)" and OpenAI uses "harness engineering". An April 2026 survey preprint (not peer-reviewed) formalizes a harness as six parts: execution loop, tool registry, context manager, state store, lifecycle hooks, evaluation interface — [DataCamp: agent harness](https://www.datacamp.com/blog/agent-harness); [Preprints.org 202604.0428](https://www.preprints.org/manuscript/202604.0428/v3)
- Google Cloud frames a harness as a deployment and runtime environment for autonomous agents, separate from orchestration frameworks — [Google Cloud: what is an agent harness](https://cloud.google.com/discover/agent-harness)
- Anthropic's long-running-agent harness work: agents work in discrete sessions with no memory of earlier ones. Compaction alone wasn't enough. With Claude Sonnet 4.5, "context anxiety" made context *resets* with structured handoff artifacts (progress files, feature lists, git history) necessary — [Anthropic: effective harnesses for long-running agents](https://anthropic.com/engineering/effective-harnesses-for-long-running-agents); [Anthropic: harness design for long-running apps](https://anthropic.com/engineering/harness-design-long-running-apps); [InfoQ, April 2026](https://infoq.com/news/2026/04/anthropic-three-agent-harness-ai/)
- Claude Agent SDK **(not re-fetched)**: the Claude Code harness as a library, with tools (file and bash), permission modes and a `canUseTool` callback, PreToolUse and PostToolUse hooks, sub-agents, skills, and automatic compaction — [Claude Agent SDK overview](https://docs.claude.com/en/api/agent-sdk/overview)

### Inferences
| Harness part | Coworker needs it? | Assumes FS or code? |
|---|---|---|
| Loop + tool registry (MCP) | Yes (core) | No |
| Hooks/middleware (before/after model, wrap tool) | Yes, as policy, redaction, budget and journal points | No |
| Todo/plan tool | Useful for multi-step runs; store as run state | No (DeepAgents' plan is state, not a file) |
| Sub-agents | Later (F-item); isolates context for research-style tasks | No |
| Compaction / tool-result clearing | Yes, for long threads | No |
| Tool-result offloading | Yes, but to Postgres or blob rows with a handle the model can re-read via a tool | Usually yes in coding harnesses; replaceable with a virtual store |
| Skills (progressive disclosure) | Yes; skills stored in the Gitea config repo and loaded as text | Coding harnesses read them from disk; a virtual loader works |
| Memory files (AGENTS.md) | Per-team memory as DB rows or config-repo docs | Filesystem in coding harnesses |
| Bash / sandbox / code execution | **No (D14)**; hand off to the coding-agent backend (D16) | Yes |
| Git-based versioning, Ralph loops | No | Yes |
- Coding harnesses (Claude Agent SDK, Codex) bundle bash and disk tools and their own permission model, which the platform would have to switch off and route through our tool gateway. That makes them a poor fit as the coworker's core loop. DeepAgents with a state or store backend, and Pydantic AI Harness, are usable without real disk, but each brings its own persistence (checkpointer, StepPersistence), which overlaps with our journal.

### Gaps
- OpenAI's own Codex-harness posts weren't fetched. I can't confirm their component list or dates.
- No source found that compares harness parts specifically for chat or enterprise coworkers (as opposed to coding agents).

## Q4. Context management for long threads and long-running runs: framework-provided vs custom

### Takeaway
Three techniques dominate: (1) zero-LLM history edits (sliding windows, clearing old tool results, clamping oversized parts); (2) LLM summarization or compaction; (3) offloading big tool results to storage behind a handle, plus search over past turns. Frameworks now ship (1) and (2) as middleware. Provider APIs also do some server-side (Anthropic context editing, compaction). For long runs, Anthropic found *resets with structured handoff state* beat compaction alone. For a durable platform the key point: compaction must be a **journaled, deterministic step**, or replay can produce a different context.

### Cited Findings
- Pydantic AI Harness compaction is "mostly zero-LLM history editing (sliding-window trimming, clearing old tool results, deduplicating repeated file reads, clamping oversized message parts)" plus LLM-based `SummarizingCompaction`. `ConversationSearch` over the StepPersistence store lets the model "recall what compaction dropped from the live context" — [Pydantic AI Harness compaction](https://pydantic.dev/docs/ai/harness/compaction/); [conversation search](https://pydantic.dev/docs/ai/harness/conversation-search/)
- Pydantic AI core also has a compaction capability page — [Pydantic AI capabilities: compaction](https://pydantic.dev/docs/ai/capabilities/compaction/)
- LangChain ships summarization middleware; Deep Agents bundles context management (summarization, offloading large tool results to its filesystem) — [LangChain blog: middleware](https://www.langchain.com/blog/how-middleware-lets-you-customize-your-agent-harness); [LangChain: anatomy of a harness](https://langchain.com/blog/the-anatomy-of-an-agent-harness)
- LangChain lists "compaction, tool-call offloading, and skills via progressive disclosure" as harness context management, with offloaded outputs saved to the filesystem — [LangChain: anatomy of a harness](https://langchain.com/blog/the-anatomy-of-an-agent-harness)
- Anthropic: compaction "summarizes earlier conversation in place" and keeps continuity but not a clean slate. Context resets with handoff artifacts became essential for long-running work — [Anthropic: harness design for long-running apps](https://anthropic.com/engineering/harness-design-long-running-apps)
- Anthropic's "context editing" (automatic clearing of stale tool results) and a "memory tool" (client-side store the model reads and writes) were announced **Sept 29, 2025**, alongside an essay on context engineering **(not re-fetched)** — [Anthropic: context management](https://www.anthropic.com/news/context-management); [Anthropic: effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- 12-Factor Agents: factor 3 "Own your context window" and factor 9 "Compact errors into context window" **(factor list not re-fetched)** — [humanlayer/12-factor-agents](https://github.com/humanlayer/12-factor-agents)
- LangGraph checkpoints pile up over long conversations and need pruning or retention — [LangGraph persistence docs](https://docs.langchain.com/oss/python/langgraph/durable-execution.md)

### Inferences
- In a replay-based design, a summarization call is itself a nondeterministic model call. Journal it as a step, with the summary as its output and the range of message IDs it replaces. The context builder then becomes a pure function of the journal: `build_context(journal_events, budget) -> messages`. Zero-LLM edits are deterministic and needn't be journaled if the code is versioned.
- Server-side provider compaction or context editing hides the effective prompt from our journal and traces. Prefer client-side strategies so the journal records exactly what the model saw, and so it stays provider-neutral (Q2 provider undecided).
- Offloading fits our stack: put large tool results (big Redmine queries, BookStack pages) in a Postgres table keyed by step ID, keep a short excerpt plus handle in context, and expose a `read_result(handle, range)` tool. That is a "virtual filesystem" with no filesystem.
- Mattermost threads give natural boundaries. Thread history is re-read from Mattermost per run (with the requester's permissions, D4), so long-thread compaction can be per-run, not a growing global memory.

### Gaps
- No quantitative comparison found (cost or quality) of compaction strategies for chat agents. Anthropic's evidence is for coding.
- Whether DeepAgents' summarization middleware is deterministic or journaled under a LangGraph checkpointer wasn't checked.

## Q5. Security patterns: prompt injection defenses and deterministic permission checks, and what frameworks provide

### Takeaway
The literature has converged: there is no reliable model-level defense against prompt injection, so security must come from **architecture**. Constrain what any single context can do (lethal trifecta, Rule of Two). Separate trusted control flow from untrusted data (dual LLM, CaMeL, plan-then-execute, action-selector). Enforce permissions deterministically outside the model. Frameworks provide *hooks* (guardrails, middleware, approval interrupts, PII redaction), but none provide identity-aware authorization, information-flow control or acting-as-the-user. Those stay platform responsibilities (the tool gateway).

### Cited Findings
- **Lethal trifecta** (Simon Willison, **June 16, 2025**): an agent combining access to private data, exposure to untrusted content and the ability to communicate externally can be made to exfiltrate data — [Willison: the lethal trifecta](https://simonwillison.net/2025/jun/16/the-lethal-trifecta/)
- **Meta's "Agents Rule of Two"** (**Oct 31, 2025**): until prompt-injection robustness is reliable, an agent should satisfy no more than two of: processing untrustworthy inputs, accessing sensitive systems or private data, and changing state or communicating externally. Willison called it "the best practical advice for building secure LLM-powered agent systems today". Meta concedes compliant designs can still fail. Critics note compliant agents can still compose into unsafe multi-agent systems — [Willison, Nov 2, 2025](https://simonwillison.net/2025/Nov/2/new-prompt-injection-papers/); [Ken Huang critique](https://kenhuangus.substack.com/p/the-rule-of-two-vs-reality-why-metas)
- **Design Patterns for Securing LLM Agents against Prompt Injections** (Beurer-Kellner, Tramèr et al., **June 2025**, arXiv 2506.08837). It proposes patterns that constrain agents so injected input can't trigger arbitrary actions, applied to ten case studies. Willison lists the six patterns as action-selector, plan-then-execute, LLM map-reduce, dual LLM, code-then-execute (CaMeL) and context-minimization — [arXiv 2506.08837](https://arxiv.org/abs/2506.08837v3); [Willison, June 13, 2025](https://simonwillison.net/2025/Jun/13/prompt-injection-design-patterns/)
- **CaMeL** (Google DeepMind, **March 2025**, arXiv 2503.18813): it extracts control and data flow from the trusted query so untrusted data can't change program flow, and adds capability-based data tagging, without model changes. AgentDojo results: 67% of tasks with provable security in v1, 77% in a later version (vs 84% undefended). Code at google-research/camel-prompt-injection — [arXiv 2503.18813](https://arxiv.org/abs/2503.18813); [Willison on CaMeL, Apr 11, 2025](https://simonwillison.net/2025/apr/11/camel/)
- Follow-ups: "Operationalizing CaMeL" for enterprise deployment (arXiv 2505.22852) and a multi-agent extension "Can CaMeLs Talk?" (arXiv 2610.05640, Oct 2026; not read) — [arXiv 2505.22852](https://arxiv.org/pdf/2505.22852); [arXiv 2610.05640](https://arxiv.org/pdf/2610.05640)
- **Dual LLM pattern** (Willison, **April 2023**, older): a privileged LLM never sees untrusted content and handles it only via symbolic variables a quarantined LLM fills **(not re-fetched)** — [Willison: dual LLM pattern](https://simonwillison.net/2023/Apr/25/dual-llm-pattern/)
- **Spotlighting / tool-output tagging** (Microsoft, Hines et al., March 2024, older): delimiting, datamarking or encoding untrusted input lowers the success rate of indirect injection but isn't a guarantee **(not re-fetched)** — [arXiv 2403.14720](https://arxiv.org/abs/2403.14720)
- 12-Factor Agents factor 7 "Contact humans with tool calls" and factor 8 "Own your control flow": the app, not the model, should own the loop, stop conditions, retries, approval gates and budget ceilings, and be able to interrupt between tool selection and execution for approval — [humanlayer/12-factor-agents](https://github.com/humanlayer/12-factor-agents); [HumanLayer blog](https://www.humanlayer.com/blog/12-factor-agents); [DevelopersDigest summary](https://www.developersdigest.tech/blog/12-factor-agents-production-principles)
- Framework facilities (hooks, not policy):
  - LangChain prebuilt middleware includes PII redaction and summarization; Deep Agents is built on middleware — [LangChain blog: middleware](https://www.langchain.com/blog/how-middleware-lets-you-customize-your-agent-harness)
  - DBOS and the OpenAI Agents SDK journal guardrails as steps — [DBOS docs: OpenAI Agents](https://docs.dbos.dev/integrations/openai-agents)
  - Pydantic AI deferred tools / `requires_approval` **(not re-fetched)** — [Pydantic AI docs](https://ai.pydantic.dev/)
  - Claude Agent SDK `canUseTool` and PreToolUse hooks **(not re-fetched)** — [Claude Agent SDK overview](https://docs.claude.com/en/api/agent-sdk/overview)
- MCP tool annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) are explicitly *hints* that clients shouldn't trust from untrusted servers **(not re-fetched)** — [MCP spec: tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)

### Inferences
- Map to the platform's rules:
  - The tool gateway's deterministic policy check (M8/M9) with acting-as-the-user (D4) is the "permission check outside the model" the literature calls for.
  - Approvals for risky writes cover the "state change" leg of the Rule of Two.
  - Tagging tool output as untrusted (spotlighting) is cheap defense-in-depth, not a control.
- Seed content (Redmine tickets, wiki pages, Mattermost messages) is untrusted input, and agents have private data plus write tools, so the full trifecta is present. Practical controls: (1) no external-egress tools (no arbitrary HTTP or email) in this build; (2) policy rules that taint a run after it reads untrusted content, so later writes need approval or are limited to the thread's own channel. That is a lightweight, run-level version of CaMeL's data-flow tracking, journaled as policy decisions. (3) Plan-then-execute for scheduled or webhook-triggered runs, where there's no human in the loop.
- Frameworks won't supply identity-aware policy, per-user credential injection or taint tracking, so the loop must expose a tool-call interception point that is guaranteed to wrap *every* call (including MCP and sub-agent calls). Check a candidate framework for this specifically: Temporal's MCP calls and DBOS's unwrapped tools are cases where calls sit outside the obvious wrapper.

### Gaps
- No framework found that ships CaMeL-style information-flow control as a product feature (CaMeL code is a research prototype).
- Didn't fetch Meta's primary Rule of Two post; wording comes via Willison and secondary commentary.

## Q6. Practitioner evidence and opinions: owning the loop vs adopting a framework, especially for platforms

### Takeaway
Practitioner consensus from 2024–2026 leans toward **own the control flow, borrow the plumbing**. Anthropic advises starting with direct API calls and simple patterns. 12-Factor Agents argues teams that ship reliable agents own prompts, context and control flow and treat the agent as a stateless reducer. Durable-execution vendors (Restate, Inngest, DBOS, Temporal) pitch themselves as "orthogonal to any agent SDK" and wrap frameworks rather than replace them. LangChain argues the harness is where the product value is and that middleware lets you customize it without giving up the framework.

### Cited Findings
- Anthropic, "Building effective agents" (**Dec 19, 2024**, older): the most successful implementations used "simple, composable patterns" rather than complex frameworks. Developers should start with LLM APIs directly, because frameworks "create extra layers of abstraction that can obscure the underlying prompts and responses" **(not re-fetched)** — [Anthropic: building effective agents](https://www.anthropic.com/engineering/building-effective-agents)
- 12-Factor Agents (Dex Horthy, HumanLayer, 2025; AI Engineer World's Fair 2025 talk). Factors include own your prompts (2), own your context window (3), unify execution state and business state (5), launch/pause/resume with simple APIs (6), contact humans with tool calls (7), own your control flow (8), small focused agents (10), trigger from anywhere (11), and make your agent a stateless reducer (12). Talk quote: owning control flow lets you "break and switch and summarize and LLM is judge" — [humanlayer/12-factor-agents](https://github.com/humanlayer/12-factor-agents); [AI Engineer talk](https://ai.engineer/talks/8kMaTybvDUw-12-factor-agents); [talk transcript](https://lawwu.github.io/transcripts/8kMaTybvDUw.html)
- Restate: agentic workflows "are just code — treat them that way". Durability should be "independent and orthogonal to any agent SDK", avoiding framework lock-in ("without handcuffs") — [Restate blog: agentic workflows are just code](https://restate.dev/blog/agentic-workflows-are-just-code-treat-them-that-way); [Restate blog: durable AI loops](https://restate.dev/blog/durable-ai-loops-fault-tolerance-across-frameworks-and-without-handcuffs)
- Inngest: a full agent needs only three primitives, starting with `step.run()` — [Inngest blog](https://www.inngest.com/blog/ai-agents-inngest-durable-steps)
- DBOS: workflows as Postgres rows let you *manage* state with SQL, not just observe it — [DBOS blog](https://www.dbos.dev/blog/why-workflows-should-be-postgres-rows)
- LangChain: "Agent = Model + Harness"; middleware lets you customize a batteries-included harness — [LangChain: anatomy](https://langchain.com/blog/the-anatomy-of-an-agent-harness); [LangChain: middleware](https://www.langchain.com/blog/how-middleware-lets-you-customize-your-agent-harness)
- Framework vendors themselves converged on "framework inside an engine" (Pydantic AI on nine engines; OpenAI Agents SDK on Temporal, DBOS and Restate). That suggests the frameworks don't see durability as their own job — [Pydantic AI durable overview](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/); [Temporal](https://docs.temporal.io/develop/python/integrations/openai-agents); [Restate OpenAI SDK](https://restate.dev/blog/durable-orchestration-for-ai-agents-with-restate-and-openai-sdk)

### Inferences
- For a *platform* (many declarative agents, one generic loop, policy and journal invariants), the loop is infrastructure that must enforce invariants across every agent. That favours owning it. Framework value goes into per-call plumbing: provider adapters, tool-schema generation, structured output validation, streaming.
- 12-Factor's "stateless reducer" plus "unify execution state and business state" fits the planned journal well: run state = fold(journal events).

### Gaps
- I didn't find a specific Hamel Husain piece on owning the loop vs frameworks. His well-known emphasis is evals and looking at your data, which supports a transparent journal and traces but isn't a direct opinion here.
- No LangChain post literally titled "the agent loop is the product" found; the closest is the harness-anatomy and middleware posts.
- No platform-scale (multi-tenant) case studies found that compare custom loops with frameworks quantitatively.

## Q7. Testing durable agents: deterministic replay, fake models, crash injection

### Takeaway
The standard toolkit: (1) fake or scripted models (Pydantic AI `TestModel`/`FunctionModel`, recorded responses); (2) replay tests that run recorded histories against new code to catch nondeterminism (Temporal `Replayer`; DBOS raises `DBOSStepNondeterminismError`); (3) crash injection by killing the worker between "step started" and "step recorded", then checking that recovery doesn't duplicate side effects (idempotency canaries). Engines give (2) and partly (3); (1) comes from frameworks; (3) is mostly DIY.

### Cited Findings
- DBOS detects divergence: if an execution records different results for the same step, it raises `DBOSStepNondeterminismError` — [DBOS workflow tutorial](https://docs.dbos.dev/python/tutorials/workflow-tutorial)
- DBOS `fork_workflow` restarts a workflow from a given step, useful for re-running from a point in tests or incidents — [DBOS blog](https://www.dbos.dev/blog/why-workflows-should-be-postgres-rows)
- Pydantic AI Harness `StepPersistence` allows continuing or forking from any settled tool-call boundary, which is usable for "resume from step N" tests — [Pydantic AI Harness step persistence](https://pydantic.dev/docs/ai/harness/step-persistence/)
- Pydantic AI testing **(not re-fetched)**: `TestModel` (auto-generates schema-valid tool calls), `FunctionModel` (scripted responses), `Agent.override(model=...)`, and `models.ALLOW_MODEL_REQUESTS = False` to block real calls in tests — [Pydantic AI testing](https://ai.pydantic.dev/testing/)
- Temporal testing **(not re-fetched)**: a time-skipping test environment and a `Replayer` that replays saved workflow histories against new code to detect nondeterminism before deploy — [Temporal Python testing suite](https://docs.temporal.io/develop/python/testing-suite)
- Restate's journal UI is presented as a debugging and audit tool — [Restate blog: OpenAI SDK](https://restate.dev/blog/durable-orchestration-for-ai-agents-with-restate-and-openai-sdk)
- LangGraph's "time travel" (replay or fork from a checkpoint) — [LangGraph persistence docs](https://docs.langchain.com/oss/python/langgraph/durable-execution.md)

### Inferences
- Tests for the custom loop, matching the M36 tiers:
  - **Fast:** a reducer unit test over a fixed journal; a fake model gateway scripted per turn; fake MCP servers.
  - **Gates:** (a) crash-and-resume: kill the worker at each journal boundary (after intent, before result; after result, before next step) and assert identical final journal and exactly one external write per idempotency key; (b) a replay test that re-folds recorded production journals with the new code and asserts no divergence; (c) permission canaries.
- A journal-as-source-of-truth design makes "golden journal" fixtures possible. Recorded runs double as eval datasets and replay tests.

### Gaps
- No engine documentation found for first-class crash-injection tooling. Teams kill processes or use fault-injection proxies themselves; no primary source checked.
- No source found on testing approval waits that span deploys (code-version drift) for LLM agents specifically.

## Recommendation: which of (a)–(d) suits this project, and the loop's interfaces

### Takeaway
Choose **(b): a custom durable loop on our own Postgres journal, using a framework only as a per-call library** (model adapters, tool schemas, structured output, streaming). Write the loop as a **stateless reducer over the journal**, so resume means "fold the journal, take the next step", not "replay code". Keep each step shaped like a Temporal activity or DBOS step so (d) remains the scaling path without a rewrite. Reject (c). (d)-with-DBOS is the credible runner-up if the language is Python and the team would rather not write the queue and recovery code.

### Cited Findings
- Every engine still retries the in-flight unit, so idempotency keys and gateway-side dedupe are needed whatever we choose — [Pydantic AI durable overview](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/); [DBOS tutorial](https://docs.dbos.dev/python/tutorials/workflow-tutorial)
- Frameworks run on many engines and treat durability as external — [Pydantic AI durable overview](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/); [Temporal + OpenAI Agents SDK](https://docs.temporal.io/develop/python/integrations/openai-agents)
- Framework-owned durability re-runs interrupted nodes and pre-interrupt code — [LangGraph durable execution](https://langchain-ai.github.io/langgraph/concepts/durable_execution)
- Engine wrappers leave some calls outside the durable or policy boundary by default (DBOS custom tools unwrapped; Temporal MCP outside workflow durability) — [DBOS Pydantic AI](https://docs.dbos.dev/integrations/pydantic-ai); [Temporal docs](https://docs.temporal.io/develop/python/integrations/openai-agents)
- Practitioners advise owning control flow and context, with the agent as a stateless reducer — [12-factor agents](https://github.com/humanlayer/12-factor-agents); [Anthropic](https://www.anthropic.com/engineering/building-effective-agents)

### Inferences
**Why not the others:**
- **(a) pure custom, no framework:** viable. With an undecided provider (Q2) and MCP everywhere, rewriting provider adapters, tool-schema generation and streaming parsing is wasted effort. Take a library for those and keep the loop.
- **(c) framework-owned durability (LangGraph checkpointer):** gives us a second state store (checkpoints) next to our journal. It re-runs interrupted nodes and code before an interrupt, and binds the policy and journal invariants to graph semantics we don't control. It also breaks "every step is a journal step" unless every node is a task.
- **(d) engine wrapping a framework:** strong guarantees, but at this project's scale it adds a second journal (DBOS `operation_outputs` or Temporal history) beside ours, code-determinism and versioning burdens for runs that wait days across deploys, and RLS or redaction questions over engine tables. Temporal and Restate also add a server. DBOS avoids the server and is MIT, so it is the best (d). Choose it only if we accept its tables as the replay cache and keep our journal as the audit and domain record.

**Shape of (b):**
- `run_state = fold(journal_events)`, with `next_step(run_state) -> StepIntent`. Workers claim runnable runs with `FOR UPDATE SKIP LOCKED`; LISTEN/NOTIFY wakes them.
- Each step has three phases: journal `intent` (with `idem_key = hash(run_id, step_no)`), execute through a gateway with that key, journal `result`.
- On crash: an intent without a result → re-execute with the same key (gateway dedupes); a result present → never re-execute.
- Waits (approval, external coding job, timer) are journal states (`waiting{kind, wake_condition, deadline}`), not live processes. That is what makes multi-day waits and deploys safe: no code replay, just re-fold.
- **Temporal migration path:** the workflow becomes `while not done: intent = next_step(state); result = await activity(intent)`, and the model-step and tool-step functions become activities unchanged.

**Minimal hooks a framework must expose to be usable as the library in (b):**
1. **Single-step model call without a hidden loop.** Give it messages and tool definitions; get back the assistant message with tool calls, *not executed*. Pydantic AI's `Agent.iter` and node-level API, deferred tools and the OpenAI Agents SDK approval interruptions are candidates; check each.
2. **External tool execution.** The framework must let the caller run tool calls (through our tool gateway) and feed results back. No framework-side MCP client calling servers directly, or at least one we can swap for our gateway.
3. **Lossless serializable history.** Message list round-trips to JSON with provider-specific parts (thinking blocks, tool IDs, cache markers) intact, so the journal can rebuild it exactly.
4. **Injectable model client.** All requests go through our model gateway for routing, token accounting and budgets. Usage is returned per call.
5. **No hidden side effects or retries.** Retries and timeouts are configurable or off, so retry policy lives in the loop.
6. **Structured output and validation** as a pure function over a model response.
7. **Instrumentation hooks:** OTel spans (GenAI semantic conventions) that we can parent under our run and step spans, with redaction before export (D13).
8. **Cancellation** at step boundaries.

**The loop's own interfaces (internal ports):**
- `Journal.append(run_id, step_no, kind, payload)` and `Journal.load(run_id)`: append-only, RLS by tenant.
- `ContextBuilder.build(events, spec, budget) -> messages`: pure. Summaries enter only as journaled steps.
- `ModelGateway.complete(run_ctx, messages, tools, idem_key) -> response + usage`
- `Policy.decide(run_ctx, tool_call) -> allow | deny | needs_approval`: deterministic, with the decision and its inputs journaled.
- `ToolGateway.call(run_ctx, tool_call, idem_key) -> result`: acts as the requester, injects credentials, redacts output and tags it untrusted.
- `Waits.register(run_id, condition)` and `Waits.resolve(event)`: approvals, timers, external jobs.
- `Budget.check(run_state)`

Per M3, write these as plain modules or functions now and define formal interfaces only where a second implementation exists (for example a fake model gateway for tests).

### Gaps
- Not verified this session whether Pydantic AI's or the OpenAI Agents SDK's TypeScript and Python APIs meet hooks 1–3 exactly (especially lossless history across providers). A focused spike should check this per candidate framework once AQ1/M32 (language) is decided.
- TypeScript-side equivalents (Mastra workflows, Vercel AI SDK with Workflow DevKit, `@temporalio/openai-agents`, DBOS TS) weren't researched in depth here.
