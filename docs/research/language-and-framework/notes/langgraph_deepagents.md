# LangGraph + LangChain v1 + DeepAgents (Python and TypeScript) as the agent framework, late 2026

Research date: 2026-11-28. Package versions were read from the PyPI JSON API and the npm registry on that date. Doc pages were read from docs.langchain.com as raw `.md`. Where a claim comes only from a search-result summary and not from a page I read, it is marked **(summary only)**.

## Q1. Current versions, stability guarantees, cadence, adoption, production users

### Takeaway
LangChain 1.x and LangGraph 1.x have been semver-stable since Oct 2025 and get very frequent releases (LangGraph Python has shipped 62 1.x releases in 13 months). DeepAgents Python is still 0.x and its minor releases break things. Adoption is the largest in the category, but Thoughtworks moved LangGraph back from Adopt to Trial in Apr 2026.

### Cited Findings
- **Python latest versions (2026-11-28):** `langgraph` 1.2.24 (2026-11-20), `langchain` 1.5.2 (2026-11-18), `langchain-core` 1.8.5 (2026-11-25), `deepagents` 0.7.42 (2026-11-26), `langgraph-checkpoint-postgres` 3.2.1 (2026-11-14), `langchain-mcp-adapters` 0.3.2 (2026-08-06, superseded, see Q6), `openevals` 0.2.5 (2026-11-12), `agentevals` 0.0.9 (2025-07-24, no release in 16 months), `langgraph-api` 0.19.1 (2026-11-26, license **Elastic-2.0**). All other packages are MIT. — [PyPI langgraph](https://pypi.org/project/langgraph/), [PyPI langchain](https://pypi.org/project/langchain/), [PyPI deepagents](https://pypi.org/project/deepagents/), [PyPI langgraph-api](https://pypi.org/project/langgraph-api/), [PyPI agentevals](https://pypi.org/project/agentevals/)
- **TS latest versions (2026-11-28):** `@langchain/langgraph` 1.7.5 (2026-11-17), `langchain` 1.6.8 (2026-11-24), `@langchain/core` 1.5.1 (2026-11-24), `deepagents` 1.17.1 (2026-11-24), `@langchain/langgraph-checkpoint-postgres` 1.1.4 (2026-11-17), `@langchain/mcp-adapters` 2.0.3 (2026-11-11), `@langchain/langgraph-api` 1.8.1 (npm license field: MIT). — [npm @langchain/langgraph](https://www.npmjs.com/package/@langchain/langgraph), [npm deepagents](https://www.npmjs.com/package/deepagents), [npm @langchain/mcp-adapters](https://www.npmjs.com/package/@langchain/mcp-adapters)
- **Version numbers don't line up across languages.** DeepAgents JS reached 1.0.0 on 2025-08-03 and is now 1.17.x, while DeepAgents Python is 0.7.x. LangGraph JS is 1.7 while LangGraph Python is 1.2. — [npm deepagents](https://www.npmjs.com/package/deepagents), [PyPI deepagents](https://pypi.org/project/deepagents/)
- **Release timeline:**
  - 2025-10-20: v1.0 of `langchain` and `langgraph` (LangGraph 1.0.0 was uploaded to PyPI on 2025-10-17).
  - langchain 1.1 (Nov 25, 2025), 1.2 (Dec 15, 2025), 1.3 (May 12, 2026), 1.4 (Sep 1, 2026), 1.5 (Nov 11, 2026).
  - langgraph 1.1 (Mar 10, 2026), 1.2 (May 12, 2026).
  - deepagents 0.4 (Feb 10, 2026), 0.5 (Apr 7), 0.6 (May 12), 0.7 (Jul 24).
  - Source: [Python changelog](https://docs.langchain.com/oss/python/releases/changelog), [PyPI langgraph](https://pypi.org/project/langgraph/)
- **Stability policy:**
  - Semver. Breaking changes to stable APIs happen only in major releases.
  - `beta` APIs "may undergo minor changes"; `alpha` APIs are experimental.
  - LangChain 1.0 is an LTS release: ACTIVE until 2.0, then MAINTENANCE for at least 1 year.
  - Deprecated features keep working through all of 1.x.
  - Source: [Versioning](https://docs.langchain.com/oss/python/versioning), [Release policy](https://docs.langchain.com/oss/python/release-policy)
- **Semver has been bent in practice:**
  - Starting in `langchain-core` 1.6.13, iterating `message.tool_calls` yields only the new part of the arguments. The changelog itself lists this under "Breaking changes", in a minor/patch release.
  - `langchain-core` 1.7.0 changed the streaming event format and requires upgrading clients before the server.
  - `langchain` 1.5 / `langchain-core` 1.8 dropped Python 3.10.
  - Source: [Python changelog](https://docs.langchain.com/oss/python/releases/changelog)
- **DeepAgents breaks things in minor releases:**
  - 0.7.0 made planning todos opt-in, removed backend shims, and changed tool output formats.
  - 0.6.0 moved persisted message history to `DeltaChannel`: "Rolling back from v0.6.0 is not supported once threads have persisted."
  - Source: [Python changelog](https://docs.langchain.com/oss/python/releases/changelog)
- **Downloads, last month:**
  - PyPI: `langchain` 156.5M, `langgraph` 61.3M, `langgraph-checkpoint-postgres` 14.1M, `deepagents` 9.8M. — [pypistats](https://pypistats.org/packages/langgraph)
  - npm (2026-10-29 to 2026-11-27): `@langchain/langgraph` 21.3M, `langchain` 17.3M, `@langchain/langgraph-checkpoint-postgres` 3.2M, `deepagents` 2.6M. — [npm downloads API](https://api.npmjs.org/downloads/point/last-month/@langchain/langgraph)
- **GitHub stars / open issues:** langgraph 45.5k / 505; langgraphjs 3.4k / 255; deepagents 31.7k / 247; deepagentsjs 1.7k / 143; langchain 150k / 789; langchainjs 18.4k / 847. — [GitHub langgraph](https://github.com/langchain-ai/langgraph), [langgraphjs](https://github.com/langchain-ai/langgraphjs), [deepagents](https://github.com/langchain-ai/deepagents), [deepagentsjs](https://github.com/langchain-ai/deepagentsjs)
- **Production users:**
  - LangChain names LinkedIn, Uber, Replit and Elastic as production LangGraph users. — [LangChain blog: Is LangGraph used in production?](https://blog.langchain.com/is-langgraph-used-in-production)
  - Its showcase page says Klarna's assistant serves 85M active users with 80% faster resolution. This is vendor marketing. — [Built with LangGraph](https://langchain.com/built-with-langgraph)
  - DeepAgents is "used in production by OpenSWE and LangSmith Fleet". Both are LangChain's own products. — [DeepAgents comparison](https://docs.langchain.com/oss/python/deepagents/comparison)
- **Thoughtworks Radar:**
  - Ring history: Trial (Apr 2025), then Adopt (Nov 2025), then back to Trial (Apr 2026).
  - Their reasoning: modelling every multi-agent system as a stateful graph with global shared state "is not always the best approach". They point to code-first designs such as Pydantic AI. — [Thoughtworks Radar: LangGraph](https://www.thoughtworks.com/radar/languages-and-frameworks/langgraph)

### Inferences
- With very frequent patch releases, the team must pin exact versions and plan for regular, deliberate upgrades. The lockfile, plus our own crash-and-resume gate, will be the real stability guarantee.
- The core runtime (`langgraph`, `langchain` agents, `langchain-core`) is stable enough to build on. DeepAgents is not a stable dependency for a platform that persists threads for days, because a minor-version bump can change the persisted checkpoint format.

### Gaps
- I found no independent (non-vendor) 2026 production case studies with numbers.
- I didn't check the GitHub issue velocity or bug severity for the Postgres checkpointers specifically.

## Q2. Checkpointing, durability modes, replay semantics, and using the checkpointer as our journal

### Takeaway
LangGraph resumes at super-step / task granularity. Within a super-step, finished tasks are restored from pending writes; the interrupted or crashed node itself re-runs from its start. So any side effect inside a node or tool must be idempotent. Python `durability="sync"` gives "checkpoint before next step"; **JS `"sync"` is weaker**. The Postgres checkpointer stores opaque serialized blobs keyed by `thread_id`. It's a fine resume store, but a poor audit journal. We should keep our own append-only journal and treat the checkpointer as derived and resumable state.

### Cited Findings
- **Durability modes, Python:**
  - `"exit"` persists only when execution exits (success, error, or interrupt), so "you cannot recover from system failures (like process crashes) mid-execution".
  - `"async"` persists while the next step runs, with "a small risk" of lost checkpoints on crash.
  - `"sync"` "writes every checkpoint before continuing execution".
  - Source: [Checkpointers (Python)](https://docs.langchain.com/oss/python/langgraph/checkpointers)
- **The default is `"async"`.** Source code: `durability = config.get(CONF, {}).get(CONFIG_KEY_DURABILITY, "async")`, and the docstring says "defaults to `"async"`". The Agent Server docs also say async is its default. — [langgraph pregel/main.py](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/langgraph/pregel/main.py), [Agent Server](https://docs.langchain.com/langsmith/agent-server)
- **JS `"sync"` is weaker than Python's.** It "persists checkpoint writes throughout the run and awaits outstanding checkpointer promises when the run finishes. Intermediate steps can proceed before those writes complete, so a process crash mid-run can still lose recent checkpoints". — [Checkpointers (JS)](https://docs.langchain.com/oss/javascript/langgraph/checkpointers)
- **First checkpoint:** in `"sync"` mode, the input checkpoint and the step-0 checkpoint are committed before the first user node runs. In every mode, a crash before the first durable checkpoint leaves the thread "indistinguishable from a thread that was never invoked". The docs recommend recording admission outside the checkpointer, "for example by committing an outbox row to your own store before you call `invoke`". — [Checkpointers (Python)](https://docs.langchain.com/oss/python/langgraph/checkpointers)
- **Resume semantics:**
  - `invoke(None, config)` "loads the latest checkpoint and retries unfinished work".
  - `Command(resume=...)`: "The interrupted node starts again from its beginning."
  - Replay from an old `checkpoint_id` re-executes later nodes, "including any LLM calls, API requests, or interrupts".
  - Source: [Checkpointers (Python)](https://docs.langchain.com/oss/python/langgraph/checkpointers)
- **Pending writes:** when a node fails mid-super-step, the writes of the nodes that succeeded in that super-step are already in `checkpoint_writes`. On resume "you don't re-run the successful nodes". — [Checkpointers (Python)](https://docs.langchain.com/oss/python/langgraph/checkpointers)
- **Each parallel tool call is its own task:** `create_agent` dispatches tool calls as `[Send("tools", [tool_call]) for tool_call in pending_tool_calls]`. Parallel tool calls are therefore separate tasks, and a finished call's result survives a crash of a sibling call. — [langchain agents/factory.py](https://github.com/langchain-ai/langchain/blob/master/libs/langchain_v1/langchain/agents/factory.py)
- **Functional API (`@entrypoint` / `@task`):**
  - Replay "starts at the beginning of the entrypoint". Completed task and subgraph results are restored, not recomputed.
  - "A task that started but did not finish may run again, so use idempotency keys or check existing results before writing."
  - Task and entrypoint inputs and outputs must be JSON-serializable.
  - JS has the same rules.
  - Source: [Functional API (Python)](https://docs.langchain.com/oss/python/langgraph/functional-api), [Functional API (JS)](https://docs.langchain.com/oss/javascript/langgraph/functional-api)
- **Interrupt caveat:** code before `interrupt()` re-runs on every resume. Don't loop `while True` with `interrupt()` inside one node, because each resume replays all earlier iterations. — [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
- **Postgres schema** (`langgraph-checkpoint-postgres`):
  - Tables: `checkpoints` (PK `thread_id, checkpoint_ns, checkpoint_id`; `checkpoint JSONB`, `metadata JSONB`), `checkpoint_blobs` (`blob BYTEA` per channel and version), `checkpoint_writes` (`blob BYTEA` per `task_id, idx`), and `checkpoint_migrations`. The library creates these with `setup()`.
  - The thread ID column is limited in length (keep it under 255 characters).
  - Source: [checkpoint-postgres base.py](https://github.com/langchain-ai/langgraph/blob/main/libs/checkpoint-postgres/langgraph/checkpoint/postgres/base.py), [Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- **Serialization:** the default `JsonPlusSerializer` uses ormsgpack and JSON, with an optional pickle fallback. `EncryptedSerializer` (AES, `LANGGRAPH_AES_KEY`) can encrypt all persisted state. — [Checkpointers (Python)](https://docs.langchain.com/oss/python/langgraph/checkpointers)
- **Growth:** "Checkpoints accumulate". The docs suggest a cron job to prune them; there's no built-in retention in the OSS library. — [Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- **`DeltaChannel` (beta, LangGraph 1.2)** stores only per-step deltas for growing channels such as message lists. That makes reading a single checkpoint row even less self-describing. — [Python changelog](https://docs.langchain.com/oss/python/releases/changelog)
- **Fault tolerance (LangGraph 1.2):** per-node timeouts, node-level error handlers, and graceful shutdown with `RunControl`. Timeouts and error handlers are **Python-only**. — [Python changelog](https://docs.langchain.com/oss/python/releases/changelog)
- **Community report:** unreliable interrupt payloads under `"async"` and `"sync"`. The suggested fix was `"exit"` at interrupt boundaries, or an extra node before the interrupt. **(summary only)** — [LangChain forum: Persisting HITL payloads](https://forum.langchain.com/t/persisting-hitl-payloads/2950)

### Inferences
- **Requirement 2 is met only partly by LangGraph alone.**
  - What works: with `durability="sync"` (Python), the model node's output is checkpointed before the tool tasks start, and finished tool tasks survive a crash. So "finished steps are not re-run" holds at task granularity.
  - What doesn't: a tool call that was in flight when the process crashed *will* re-run. This is exactly the case our tool gateway's idempotency key must cover. LangGraph's own docs push that responsibility onto us.
- **Deriving the idempotency key:** derive it from stable identifiers: `run_id` (our journal), the model message ID and `tool_call.id` (persisted in the checkpoint before tools run), and the tool name. Then a re-run of the same tool call hits the gateway's dedupe table, and the gateway returns the stored result instead of calling Gitea or Redmine again.
- **Don't use the checkpointer as the journal.** Reasons:
  - The checkpointer stores opaque msgpack/BYTEA blobs, which are hard to query in SQL, unusable for audit reports, and don't fit Postgres RLS by tenant without wrapping.
  - It's mutable: pruning, TTLs, and the `DeltaChannel` format change.
  - Its format is owned by the library and changes across versions; DeepAgents 0.6 broke rollback.
  - It doesn't record admission (see the outbox advice above).
- **Use it as a resume cache next to our journal:**
  1. Our journal, an append-only table we own, records admission, each model request and response, each tool call with its policy decision, idempotency key and result, approvals, and budget debits.
  2. The LangGraph checkpointer (same Postgres, separate schema) holds the graph's resumable state.
  3. The journal is the source of truth. If they disagree, we can rebuild a thread or fail it, and the gateways' dedupe keeps re-execution safe.
- **Alternative: write our own checkpointer.** `BaseCheckpointSaver` has a small interface (`put`, `put_writes`, `get_tuple`, `list`), so we could write one that stores checkpoints inside our journal tables. That's feasible, but we would own a format that is meant to be internal.
- **JS and requirement 2:** because JS `"sync"` doesn't block between steps, the JS stack offers weaker crash guarantees unless our own journal and gateways make up for it. This is a concrete Python-over-TS argument if LangGraph is chosen.

### Gaps
- I didn't verify whether `PostgresSaver` writes each checkpoint and its `checkpoint_writes` in one transaction, or what happens with concurrent runs on the same thread outside Agent Server. Agent Server handles this for you; the OSS library leaves double-texting and locking to us.
- I didn't find an official statement on checkpoint schema migration guarantees across `langgraph-checkpoint-postgres` major versions (it is now at 3.x).

## Q3. Human-in-the-loop: interrupt(), Command(resume), HumanInTheLoopMiddleware, waiting days

### Takeaway
LangGraph's HITL model fits chat approvals well: a typed interrupt payload, a resume by interrupt ID, no process held open while waiting, and since langchain 1.4.6 one interrupt per tool call. A wait of several days is just a persisted thread with no TTL. The policy (which risk class needs approval, and who may approve) has to come from our policy engine, not from static `interrupt_on` maps.

### Cited Findings
- **How an interrupt waits:** when an interrupt fires, LangGraph saves state with the checkpointer, and the "graph waits indefinitely" until it's resumed with `Command(resume=...)`. Parallel interrupts are resumed together by mapping interrupt IDs to resume values. — [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
- **`HumanInTheLoopMiddleware` decisions:**
  - Four decisions: `approve`, `edit`, `reject` and `respond`, configured per tool in `interrupt_on` (`True`, `False`, or an `InterruptOnConfig` with `allowed_decisions`, `description_prefix`, and so on).
  - It requires a checkpointer; the docs name `AsyncPostgresSaver` for production.
  - Source: [Human-in-the-loop (LangChain)](https://docs.langchain.com/oss/python/langchain/human-in-the-loop)
- **langchain 1.4.6 (2026-10-14):**
  - `interrupt_mode="per_call"` gives each gated tool call its own interrupt, answered by ID. It's planned to become the default in the next major.
  - Each interrupt carries a `response_schema` (so a UI can build its form from it).
  - An invalid answer is rejected before it's saved.
  - An `edit` can't switch tools and is validated against the tool's schema.
  - Source: [Python changelog](https://docs.langchain.com/oss/python/releases/changelog)
- **MCP annotations:** the MCP tool metadata exposes `destructive_hint` and `read_only_hint`, documented for "gating destructive tools behind approval". MCP elicitation requests surface as a LangGraph `interrupt()`. — [MCP tools](https://docs.langchain.com/oss/python/langchain/mcp/tools), [Python changelog](https://docs.langchain.com/oss/python/releases/changelog)
- **`AutoModeMiddleware`** (beta, langchain 1.5) uses a decision model to classify tool calls and block risky ones. — [Built-in middleware](https://docs.langchain.com/oss/python/langchain/middleware/built-in)

### Inferences
- **Approval flow:**
  1. A custom `wrap_tool_call` middleware (or a small fork of the HITL middleware) asks our policy engine for the risk class.
  2. For risky classes it calls `interrupt()` with a payload naming the approver set.
  3. Our Mattermost adapter renders buttons from `response_schema`.
  4. The click handler calls `Command(resume={id: decision})` on the thread.
- **Waiting days:** LangGraph itself has no timer. Approval timeouts and reminders must come from our scheduler, which resumes with a synthetic `reject`.
- **Don't use `AutoModeMiddleware` as the policy check.** It is LLM-based and probabilistic, which contradicts a default-deny, rule-based policy. At most it could add an extra signal.

### Gaps
- I didn't confirm whether JS has `interrupt_mode="per_call"` and `response_schema` yet. The JS changelog doesn't mention them.

## Q4. LangChain v1 middleware: can it implement per-call policy, idempotency, redaction, budgets? Built-in middleware

### Takeaway
Yes. `wrap_model_call` and `wrap_tool_call` see every model and tool call, which makes them the right seam to route through our gateways. The built-in middleware covers retries, fallbacks, call limits, summarization, PII and HITL. Security-relevant checks must still be enforced in the gateway services themselves, not only in in-process middleware.

### Cited Findings
- **Hooks:**
  - Node-style: `before_agent` (once per invocation), `before_model`, `after_model`, `after_agent`.
  - Wrap-style: `wrap_model_call` and `wrap_tool_call`, "around each" call, with a `handler` you call or skip.
  - Hooks can `jump_to` `end`/`tools`/`model`, declare a `state_schema`, and return state updates or `Command`s.
  - Source: [Custom middleware](https://docs.langchain.com/oss/python/langchain/middleware/custom)
- **Built-in, provider-agnostic (Python):**
  - Error handling and retries: `ToolErrorMiddleware`, `ToolRetryMiddleware`, `ModelRetryMiddleware`, `ModelFallbackMiddleware`, `ModelRefusalMiddleware`.
  - Context: `SummarizationMiddleware`, `ContextEditingMiddleware`.
  - Control: `HumanInTheLoopMiddleware`, `ModelCallLimitMiddleware` (per thread or run), `ToolCallLimitMiddleware` (global or per tool).
  - Safety: `PIIMiddleware`.
  - Planning and tool choice: `TodoListMiddleware`, `LLMToolSelectorMiddleware`, `ModelRouterMiddleware` (beta), `AutoModeMiddleware` (beta), `ProviderToolSearchMiddleware`.
  - Execution and files: `ShellToolMiddleware`, `FilesystemMiddleware`, `SubAgentMiddleware`, `RubricMiddleware`, `FilesystemFileSearchMiddleware`.
  - Testing: `LLMToolEmulator`.
  - Provider-specific: Anthropic, AWS Bedrock and OpenAI middleware.
  - Source: [Built-in middleware (Python)](https://docs.langchain.com/oss/python/langchain/middleware/built-in)
- **`PIIMiddleware`:**
  - Strategies: `block`, `redact` (default, `[REDACTED_{TYPE}]`), `mask`, `hash`.
  - Inputs are checked by default; outputs are off by default; tool results only with `apply_to_tool_results=True` (default False).
  - Source: [Built-in middleware (Python)](https://docs.langchain.com/oss/python/langchain/middleware/built-in)
- **JS built-in list:** tool error, tool retry, model retry, model fallback, model refusal, summarization, HITL, model and tool call limits, PII, to-do, LLM tool selector, provider tool search, filesystem, subagent, context editing, LLM tool emulator, plus provider-specific ones. **Not listed in JS:** `ModelRouterMiddleware`, `AutoModeMiddleware`, `ShellToolMiddleware`, `RubricMiddleware`, `FilesystemFileSearchMiddleware`. — [Built-in middleware (JS)](https://docs.langchain.com/oss/javascript/langchain/middleware/built-in)
- **The MCP layer moved to middleware:** `langchain-mcp-adapters` tool interceptors "are gone", replaced by `@wrap_tool_call` middleware. — [Migrate from langchain-mcp-adapters](https://docs.langchain.com/oss/python/migrate/langchain-mcp-adapters)

### Inferences
- **Mapping to our gateways:**
  - **Model gateway:** point the chat model at our gateway's base URL (an OpenAI- or Anthropic-compatible endpoint), so every model call physically goes through it. Use `wrap_model_call` to attach run, agent and requester headers and the journal step ID, and to check the budget before the call.
  - **Tool gateway:** expose tools as MCP servers reached only through our gateway. Use `wrap_tool_call` to attach the idempotency key (`run_id` plus `tool_call.id`), the requester identity and the journal step, and to turn a policy deny into a `ToolMessage(status="error")`.
  - The gateway does the authoritative policy check, secret injection, redaction and dedupe. Middleware is the client side of it, so a bug in agent code can't bypass the policy.
- **Built-ins to reuse as-is:** `ModelCallLimitMiddleware`, `ToolCallLimitMiddleware`, `ModelFallbackMiddleware`, `ModelRetryMiddleware`, `SummarizationMiddleware`, `ContextEditingMiddleware`.
- **What to write ourselves:** the budget (cost-based, layered per team, agent and requester) must be our own, because the built-in limits only count calls.
- **Two paths to watch:** `ShellToolMiddleware` and the code interpreter must never be in the allowlist (D14). `LLMToolSelectorMiddleware` and `ModelRouterMiddleware` make extra model calls; these still go through our gateway, but they must be journalled and budgeted too.

### Gaps
- I didn't verify whether middleware hooks run inside the same LangGraph task as the model or tool call. That determines whether a pre-call journal write in `wrap_tool_call` is replayed or skipped on resume. It looks likely, since the model node and the tool tasks are graph nodes, but it needs a spike test.

## Q5. Deterministic workflows plus LLM routing: Graph API vs functional API, subgraphs, multi-agent

### Takeaway
LangGraph is the strongest option in this ecosystem for mixing deterministic steps with agent loops. `create_agent` returns a compiled graph that can be a node or subgraph inside a hand-written StateGraph or `@entrypoint`. Multi-agent patterns are now documented as patterns inside LangChain, not as separate libraries.

### Cited Findings
- **Functional vs Graph API:** the Functional API uses ordinary control flow, keeps values scoped to the entrypoint and its tasks instead of a shared state schema, and saves task results on the entrypoint checkpoint rather than after each super-step. — [Functional API](https://docs.langchain.com/oss/python/langgraph/functional-api)
- **Multi-agent docs:** pages for subagents, handoffs, router, skills and custom workflow patterns. There's also a migration guide away from `langgraph-supervisor`, which signals that the prebuilt supervisor and swarm packages are legacy. — [Python docs index](https://docs.langchain.com/_llms/agent-runtime/build/python.txt), [Migrate from langgraph-supervisor](https://docs.langchain.com/oss/python/migrate/langgraph-supervisor)
- **Subgraph state:** each subgraph manages its own checkpoint namespace, so the parent may not see a subgraph's state changes right away. — [Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- **Thoughtworks critique:** global shared graph state isn't always the right model. — [Thoughtworks Radar](https://www.thoughtworks.com/radar/languages-and-frameworks/langgraph)

### Inferences
- **For declarative YAML specs (requirement 6):** one generic builder turns a spec into `create_agent(model, tools, system_prompt, middleware=[...])`. Optional deterministic pre and post steps can be wrapped in a small StateGraph. Avoid letting specs define arbitrary graphs at this stage.
- **Multi-agent:** for "agents delegating to agents", use the subagents-as-tools pattern, so every delegation is just another gateway-checked tool call.

### Gaps
- I didn't read the multi-agent pages in detail. I don't know whether swarm or handoff primitives are still maintained in JS.

## Q6. MCP: adapters maturity, per-run/per-tenant tool sets, Streamable HTTP, auth headers

### Takeaway
MCP support is being rebuilt.
- **Python (Sep 2026):** moved into `langchain.mcp` (`MCPAdapter`, built on FastMCP, **beta**) and replaced `langchain-mcp-adapters`.
- **JS:** `@langchain/mcp-adapters` 2.0 has the same `MCPAdapter` shape.

Both handle Streamable HTTP and per-user auth. Expect API churn.

### Cited Findings
- **Python `MCPAdapter`:**
  - `langchain.mcp` requires `langchain[mcp]>=1.4.0` and is in beta (it raises `LangChainBetaWarning`; the API may change).
  - It infers the transport: an http(s) URL means Streamable HTTP, a `Path` means stdio, an in-process FastMCP server means in-memory ("Ideal for tests"), or you can pass an `MCPConfig` dict or a prebuilt `fastmcp.Client`.
  - String targets that don't look like URLs are rejected, because FastMCP would otherwise launch them as a file.
  - Source: [MCP (Python)](https://docs.langchain.com/oss/python/langchain/mcp)
- **Migration changes from `langchain-mcp-adapters`:**
  - `MultiServerMCPClient` is replaced by `MCPAdapter`.
  - Per-connection `headers` move to `StreamableHttpTransport(url, headers=...)`; auth moves onto the `fastmcp.Client` (a bearer token, `"oauth"`, or any `httpx.Auth`).
  - `handle_tool_errors` is removed: `isError=True` becomes `ToolMessage(status="error")`, and transport failures raise.
  - Each returned tool "opens its own session per call".
  - Server-pushed sampling and roots aren't supported in the modern sessionless MCP era.
  - Source: [Migrate from langchain-mcp-adapters](https://docs.langchain.com/oss/python/migrate/langchain-mcp-adapters)
- **Per-user auth:** the documented pattern authenticates the caller at Agent Server, then in a graph factory reads `runtime.user.identity` and builds the MCP client with a per-user token. — [MCP authentication](https://docs.langchain.com/oss/python/langchain/mcp/auth)
- **Tool metadata:** each tool carries MCP provenance (server name and version, annotations such as `destructive_hint` and `read_only_hint`, and `_meta`). — [MCP tools](https://docs.langchain.com/oss/python/langchain/mcp/tools)
- **JS:** the docs require `@langchain/mcp-adapters` 2.0+ with `MCPAdapter`; a 1.x guide is kept separately. The 1.x docs had a `beforeToolCall` hook that could change `args` and `headers` **(summary only)**. — [MCP (JS)](https://docs.langchain.com/oss/javascript/langchain/mcp), [MCP v1 (JS)](https://docs.langchain.com/oss/javascript/langchain/mcp-v1)

### Inferences
- **Per-run, per-tenant tool sets** are straightforward without Agent Server. For each run, resolve the spec's tool allowlist and build the adapter pointed at our tool gateway (with headers carrying the run, requester and idempotency context). Then filter `list_tools()` by policy before passing the tools to `create_agent`.
- **Keep gateway authorization independent of the adapter.** The per-user-auth docs assume Agent Server's auth handler; we'd use our own identity mapping (D4) instead.
- **Beta status is a risk.** Wrap `MCPAdapter` behind a thin module of our own so that API churn stays in one place.

### Gaps
- I didn't verify how per-call dynamic headers (for example a per-tool-call idempotency key) are passed in the new Python `MCPAdapter`. Per-connection headers and `wrap_tool_call` are documented, but injecting per-call headers isn't. The fallback is to put the key in MCP `_meta` or tool arguments; this needs a spike.

## Q7. Observability: LangSmith coupling vs plain OpenTelemetry to Jaeger/Phoenix; redaction

### Takeaway
LangSmith is the first-class path, but it isn't required. LangChain and LangGraph can emit OTel spans (`LANGSMITH_OTEL_ENABLED`, `LANGSMITH_OTEL_ONLY=true`), and Arize's OpenInference instrumentors (Apache-2.0, current) export to Phoenix. The docs strongly steer users toward LangSmith accounts.

### Cited Findings
- **OTel export:**
  - `LANGSMITH_OTEL_ENABLED=true` turns on OTel spans for LangChain and LangGraph apps.
  - "To send traces only to your OTEL endpoint, set `LANGSMITH_OTEL_ONLY="true"`" (recommended `langsmith` ≥ 0.4.25).
  - A Collector can fan out to LangSmith plus other backends.
  - Source: [Trace with OpenTelemetry](https://docs.langchain.com/langsmith/trace-with-opentelemetry)
- **Default tracing docs** assume a LangSmith account and API key, plus `LANGSMITH_AGENT_ID` and `LANGSMITH_AGENT_ENVIRONMENT`. — [LangGraph observability](https://docs.langchain.com/oss/python/langgraph/observability)
- **OpenInference instrumentation:** `openinference-instrumentation-langchain` 0.1.90 (2026-11-21, Apache-2.0) and `@arizeai/openinference-instrumentation-langchain` 4.2.4 (2026-11-21). — [PyPI](https://pypi.org/project/openinference-instrumentation-langchain/), [npm](https://www.npmjs.com/package/@arizeai/openinference-instrumentation-langchain)
- **Paid overlap:** LangSmith now sells an "LLM Gateway" (spend, rate-limit and model-access policies) and a "Tool Gateway" under "Agent Governance". These overlap our own gateways (M28/M4), but they're SaaS or Enterprise products. — [Docs index: Agent Governance](https://docs.langchain.com/_llms/agent-governance.txt)

### Inferences
- **Recommended setup:** OpenInference or OTel instrumentation, then an OTel SDK span processor of our own that redacts, then OTLP to Phoenix or Jaeger. Plus spans emitted by our two gateways, which carry the authoritative attributes.
- **Redaction** must happen in our span processor or collector, not in framework settings. Middleware-level `PIIMiddleware` changes what the model sees, not what gets traced.
- The LangSmith-flavoured env vars and SDK are still a dependency on the OTel path (`langsmith` package), but no account is needed when `LANGSMITH_OTEL_ONLY` is set. I haven't verified that end to end.

### Gaps
- I didn't verify the exact span and attribute names LangGraph emits via `LANGSMITH_OTEL_ENABLED`, or whether OpenInference captures LangGraph node and task structure, middleware hooks and interrupts.
- I didn't confirm the LangSmith SDK's `hide_inputs`/`hide_outputs` options for the OTel path.

## Q8. Self-hosting: is open-source LangGraph enough? What is locked to the paid platform?

### Takeaway
Libraries and checkpointers are MIT and enough for our design. The **Agent Server** (assistants, threads, runs API, task queue, crons, double-texting, webhooks, auth handlers, TTLs, Studio integration) is `langgraph-api` under **Elastic-2.0**. Self-hosting it requires a LangSmith license key and egress to `beacon.langchain.com`. We'd build our own run queue, triggers, scheduling and concurrency control, which the platform design already plans to own.

### Cited Findings
- **What Agent Server provides:**
  - Assistants, threads, runs, the cron jobs API, streaming, human review, double-texting handling, webhooks, and a store.
  - Postgres holds assistants, threads, runs, crons, checkpoints and the store. Redis is only for signalling, cancellation and pub/sub.
  - It runs either as a single host or as split API and queue workers.
  - "Do not configure [checkpointers/stores] in your graph code because the server needs to manage them."
  - Source: [Agent Server](https://docs.langchain.com/langsmith/agent-server)
- **Standalone server needs:** `REDIS_URI`, `DATABASE_URI`, `LANGSMITH_API_KEY` and `LANGGRAPH_CLOUD_LICENSE_KEY` ("used to authenticate ONCE at server start up"), plus egress to `https://beacon.langchain.com` "for license verification and usage reporting if not running in air-gapped mode". The Compose example uses `postgres:16` and `redis:6`. — [Deploy standalone server](https://docs.langchain.com/langsmith/deploy-standalone-server)
- **License:** `langgraph-api` on PyPI is licensed Elastic-2.0. — [PyPI langgraph-api](https://pypi.org/project/langgraph-api/)
- **Self-hosted LangSmith** is "an add-on to the Enterprise plan". — [Self-hosted LangSmith](https://docs.langchain.com/langsmith/self-hosted)
- **Community picture (summary only):**
  - Earlier docs described a free "Self-Hosted Lite" tier (up to 1M node executions per year, no crons, a key from a Plus plan).
  - Forum users disagree on whether the server runs without a key.
  - Source: [Forum: self-hosting LangGraph Server without keys](https://forum.langchain.com/t/best-practices-for-self-hosting-langgraph-server-oss-without-langgraph-keys/3779), [Forum: free self-hosted Agent Server](https://forum.langchain.com/t/free-self-hosted-langgraph-agent-server-how-to-separate-api-and-queue-workers-using-docker/3409)
- **Features that need LangSmith Deployment:** DeepAgents async subagents "Requires LangSmith Deployment". — [Python changelog](https://docs.langchain.com/oss/python/releases/changelog)

### Inferences
- **Plan:** don't use Agent Server. It conflicts with "no paid SaaS required" and with owning the run loop and journal. Its license, its beacon egress and its rule of "don't configure the checkpointer yourself" are each a problem.
- **What we lose:**
  - The task queue and workers: our Postgres queue (S2) replaces it.
  - Double-texting policy: we enforce one active run per thread with a row lock.
  - Crons: our scheduler trigger (M19).
  - Studio and the Agent Chat UI: we can run `langgraph dev` locally for coding-agent debugging only.
  - Agent Server-only features such as DeepAgents async subagents and the Agent Server auth flow for per-user MCP.
- `@langchain/langgraph-api` on npm reports MIT. I didn't check whether it's a full server or only the local dev server.

### Gaps
- I couldn't confirm from an official 2026 page whether a free or Lite self-hosted tier still exists.
- I didn't verify the open-source Agent Server replacements, such as Aegra (seen only as [a fork-archive repo](https://github.com/fork-archive-hub/aegra-langgraph)).

## Q9. DeepAgents: what it is, maturity, Python vs JS, backends and sandboxes; fit with "own the loop, no code execution"

### Takeaway
DeepAgents is `create_agent` plus an opinionated middleware stack: a virtual filesystem, a `task` subagent tool, opt-in todos, summarization and offloading, skills (`SKILL.md`), memory (`AGENTS.md`), and optional sandbox `execute` or a QuickJS `eval`. Its pieces now ship as LangChain middleware. So we can pick the useful ones (filesystem over a Store backend, subagents, summarization) and skip the harness, its 0.x churn and its execution features.

### Cited Findings
- **What it is:** "the agent harness for complex, multi-step work". Built-in tools: filesystem (`ls`, `read_file`, `write_file`, `edit_file`, `delete`, `glob`, `grep`), planning (`write_todos`, opt-in since v0.7), subagents (`task`), shell (`execute`, sandbox backends only). It uses the LangGraph runtime for durable execution. — [DeepAgents overview](https://docs.langchain.com/oss/python/deepagents/overview)
- **Code execution:**
  - Sandbox backends provide `execute`; "Non-sandbox backends hide it automatically".
  - A `tools` allowlist on `FilesystemMiddleware` or harness-profile `excluded_tools` can hide it.
  - Interpreters provide an `eval` tool running JavaScript in QuickJS (experimental `CodeInterpreterMiddleware`, v0.6).
  - Source: [DeepAgents overview](https://docs.langchain.com/oss/python/deepagents/overview), [Python changelog](https://docs.langchain.com/oss/python/releases/changelog)
- **Backends:** StateBackend, StoreBackend (needs an explicit `namespace` since v0.7), FilesystemBackend, composite routing, `ContextHubBackend` (LangSmith Hub), and sandbox integrations (`langchain-modal`, `langchain-daytona`, `langchain-runloop`). — [Python changelog](https://docs.langchain.com/oss/python/releases/changelog), [Backends](https://docs.langchain.com/oss/python/deepagents/backends)
- **Its pieces are now plain middleware:** `FilesystemMiddleware`, `SubAgentMiddleware` and `RubricMiddleware` are listed as LangChain built-in middleware "from Deep Agents". — [Built-in middleware](https://docs.langchain.com/oss/python/langchain/middleware/built-in)
- **v0.7 changes:** cut default-turn input tokens by 65% (5,395 to 1,895) and added harness profiles per provider or model. — [Python changelog](https://docs.langchain.com/oss/python/releases/changelog)
- **Positioning:**
  - Compared against the Claude Agent SDK.
  - Claims built-in multi-tenancy (scoped threads, per-user sandboxes, RBAC).
  - The default deployment is "Managed Deep Agents" on LangSmith; self-hosting uses the standalone Agent Server image.
  - Source: [DeepAgents comparison](https://docs.langchain.com/oss/python/deepagents/comparison)
- **JS:** `deepagents` on npm (1.17.1) has the same concepts: a virtual filesystem with pluggable backends, subagents, HITL, "sandboxed shell execution and an in-process JavaScript interpreter". — [DeepAgents overview (JS)](https://docs.langchain.com/oss/javascript/deepagents/overview)
- **Skills follow the Agent Skills standard (`SKILL.md`):** frontmatter is read at startup and the full body is loaded on demand. Memory files (`AGENTS.md`) are always loaded. — [DeepAgents overview](https://docs.langchain.com/oss/python/deepagents/overview)

### Inferences
- **Fit:** DeepAgents doesn't hide tool calls, since it's still middleware on `create_agent`, so it isn't disqualified. But its defaults and its docs assume Agent Server, sandboxes and LangSmith.
- **What it adds over `create_agent`:**
  - A context-management harness (filesystem offloading, subagent isolation, summarization).
  - Skills loading.
  - These are useful for long Gitea/Redmine/BookStack research tasks.
- **Recommended use:** build on `create_agent`. Add `SummarizationMiddleware` and `ContextEditingMiddleware`, and optionally `FilesystemMiddleware` with a Store backend we control and with `execute` excluded.
- **Skills:** load skills ourselves from the Gitea config repo (S7). This avoids `deepagents` 0.x breaking changes and keeps D14 enforced by construction, because no sandbox or interpreter package is installed.
- **Naming hazard:** DeepAgents' convention of `AGENTS.md` for memory collides with this repo's rule that platform-agent content must never use `AGENTS.md` names. Platform-agent memory files would need other names.

### Gaps
- I didn't do a feature-by-feature parity check between deepagents (Python) and deepagentsjs. The JS changelog's last DeepAgents entry is `v1.9.0-alpha.0` (Mar 24, 2026), so the changelog lags npm.

## Q10. Python vs TypeScript parity

### Takeaway
Python leads. Core concepts (graphs, functional API, interrupts, Postgres checkpointer, middleware, MCP adapter, DeepAgents) exist in both, but several gaps matter here:
- JS `"sync"` durability is weaker.
- Per-node timeouts and error handlers are Python-only.
- Several new middleware are Python-only.
- The JS ecosystem is about 3–10× smaller by downloads and stars.

### Cited Findings
- **Durability:** JS `"sync"` doesn't block steps on checkpoint writes. — [Checkpointers (JS)](https://docs.langchain.com/oss/javascript/langgraph/checkpointers)
- **Fault tolerance:** "Timeouts and error handlers are Python-only; retry policies continue to work in both Python and TypeScript." (LangGraph 1.2) — [Python changelog](https://docs.langchain.com/oss/python/releases/changelog)
- **Middleware:** `ModelRouter`, `AutoMode`, `ShellTool`, `Rubric` and `FilesystemFileSearch` appear in the Python built-in list but not in JS. — [Built-in middleware (Python)](https://docs.langchain.com/oss/python/langchain/middleware/built-in), [Built-in middleware (JS)](https://docs.langchain.com/oss/javascript/langchain/middleware/built-in)
- **Same in both:** the functional API resume and idempotency rules. — [Functional API (JS)](https://docs.langchain.com/oss/javascript/langgraph/functional-api)
- **MCP:** both have `MCPAdapter`. Python's is beta inside `langchain`; JS has `@langchain/mcp-adapters` 2.x. — [MCP (Python)](https://docs.langchain.com/oss/python/langchain/mcp), [MCP (JS)](https://docs.langchain.com/oss/javascript/langchain/mcp)
- **Ecosystem size:** langgraph 45.5k stars vs langgraphjs 3.4k; deepagents 31.7k vs deepagentsjs 1.7k. PyPI `langgraph` 61.3M/month vs npm `@langchain/langgraph` 21.3M/month. — [GitHub](https://github.com/langchain-ai/langgraphjs), [pypistats](https://pypistats.org/packages/langgraph), [npm downloads](https://api.npmjs.org/downloads/point/last-month/@langchain/langgraph)
- **Docs coverage** is close: 245 Python pages vs 241 TypeScript pages. — [Docs index](https://docs.langchain.com/llms.txt)

### Inferences
- If LangGraph is chosen, Python is the safer language (M32/AQ1), mainly because of the durability semantics and the fault-tolerance features.
- Typical lag for JS appears to be weeks to months per feature. I didn't measure it systematically.

### Gaps
- I have no systematic measurement of the JS feature lag. I didn't check `PostgresSaver` JS feature parity (encryption serializer, delta channels).

## Q11. Testing: fake models, deterministic tests, evals without SaaS

### Takeaway
Scripted fake models are first-class (`GenericFakeChatModel` scripts exact tool calls), in-memory checkpointers and in-process MCP servers make fast unit tests easy, and `agentevals` does deterministic trajectory matching offline. Running evals at scale is steered toward LangSmith (SaaS), and `agentevals` is stale.

### Cited Findings
- **Fake models:** `GenericFakeChatModel(messages=iter([...]))` scripts exact `AIMessage`s, including tool calls. `FakeListChatModel` cycles through text responses. Use `InMemorySaver` for persistence in tests. — [Unit testing](https://docs.langchain.com/oss/python/langchain/test/unit-testing)
- **In-process MCP:** `MCPAdapter(server)` connects to an in-process FastMCP server "Ideal for tests". — [MCP (Python)](https://docs.langchain.com/oss/python/langchain/mcp)
- **Trajectory evals:** `agentevals` `create_trajectory_match_evaluator` has modes `strict`, `unordered`, `subset` and `superset`, plus LLM-as-judge evaluators. — [Evals](https://docs.langchain.com/oss/python/langchain/test/evals)
- **Package activity:** `agentevals` latest is 0.0.9 (2025-07-24); `openevals` 0.2.5 (2026-11-12). — [PyPI agentevals](https://pypi.org/project/agentevals/), [PyPI openevals](https://pypi.org/project/openevals/)
- **Tool emulation:** `LLMToolEmulator` replaces tool execution with LLM-generated responses for testing. — [Built-in middleware](https://docs.langchain.com/oss/python/langchain/middleware/built-in)

### Inferences
- **Fast tier:** fake model, in-memory checkpointer, and an in-process fake MCP tool gateway. Crash and resume can be tested by raising inside a tool task, then calling `invoke(None, config)` against Postgres in a test container.
- **Eval tier:** real models through our gateway plus `agentevals`/`openevals` evaluators run under pytest. Results go to our own store or Phoenix datasets, not LangSmith.

### Gaps
- I didn't verify whether the LangSmith pytest plugin or `evaluate()` can run without a LangSmith account.

## Q12. Known criticisms 2025–2026 and whether v1 addressed them

### Takeaway
The criticisms are about abstraction weight, debugging that leans on LangSmith, state and checkpoint surprises, and churn. v1 addressed the API sprawl: one `create_agent`, middleware instead of chains, and semver. But high release frequency, breaking changes in minor releases (core 1.6.13, DeepAgents) and checkpoint-format coupling remain.

### Cited Findings
- **Thoughtworks:** downgraded LangGraph to Trial in Apr 2026 because a global shared-state graph isn't always appropriate; it prefers code-first agents. — [Thoughtworks Radar](https://www.thoughtworks.com/radar/languages-and-frameworks/langgraph)
- **Practitioner write-ups (summary only):**
  - Debugging requires tracing state transitions across nodes, which needs LangSmith or your own observability.
  - Inherited "abstraction-heavy" LangChain design.
  - Silent state loss when reducers merge unexpectedly.
  - Checkpoints as a "hidden failure layer".
  - Source: [DEV: LangGraph Review 2026](https://dev.to/guang_diyuzhi_74b0fec2c09/langgraph-review-building-reliable-ai-agents-in-2026-3nc2), [DEV: Three LangGraph rewrites](https://dev.to/elenarevicheva/three-langgraph-rewrites-what-stateful-agents-actually-cost-in-production-25on), [Obliq: LangGraph checkpoints, the hidden failure layer](https://obliqnews.com/langgraph-checkpoints-the-hidden-failure-layer/), [Kongchang: cost of abstraction](https://www.kongchang.com/en/articles/does-langchain-really-make-agent-development-easier-a-developer-reflects-on-the-cost-of-abstraction)
- **Churn evidence from LangChain itself:**
  - The tool-call streaming change in core 1.6.13 and 1.7.0.
  - The MCP package was replaced within a year (adapters, then `langchain.mcp` beta).
  - DeepAgents breaking changes in 0.6 and 0.7.
  - Streaming APIs went v2, then v3 (LangGraph 1.1 and 1.2).
  - Source: [Python changelog](https://docs.langchain.com/oss/python/releases/changelog)
- **Docs funnel users to the paid platform:** LangSmith CTAs on most pages, "Managed Deep Agents" as the default deployment, and paid "LLM Gateway"/"Tool Gateway" products. — [DeepAgents comparison](https://docs.langchain.com/oss/python/deepagents/comparison), [Docs index](https://docs.langchain.com/_llms/agent-governance.txt)

### Inferences
- **For our use:** the abstraction cost is moderate, since we'd use `create_agent`, middleware, the checkpointer and interrupts, not chains or LCEL. Debugging without LangSmith is workable once our journal and OTel spans hold the authoritative record.

### Gaps
- I didn't read the practitioner articles in full; their claims are from search summaries.
- I have no performance benchmarks of LangGraph overhead (checkpoint write latency per step on Postgres) from 2026.

## Q13. Fit verdict for this project, integration split, main risks

### Takeaway
**Conditional fit: a good choice for the agent loop in Python, used as a library, without Agent Server, LangSmith or the DeepAgents harness.** LangGraph's checkpoint/interrupt model and LangChain v1 middleware fit the gateway-first, approval-heavy, durable design better than frameworks that hide the loop. But the platform must keep its own journal and its own idempotency, because LangGraph re-runs in-flight nodes. If the team prefers TypeScript, LangGraph.js is weaker on durability and lags on features. I'd rather pick a TS-native option than LangGraph.js.

### Cited Findings
- See Q2: re-run semantics, durability modes, JS `"sync"`.
- See Q4: wrap hooks.
- See Q8: Agent Server license and egress.

### Inferences
- **What LangGraph and LangChain own:**
  - The per-run agent loop (`create_agent`, model to tools to model).
  - Optional deterministic wrapper graphs.
  - The checkpointer as resumable state: `AsyncPostgresSaver` in its own Postgres schema, `durability="sync"`, `EncryptedSerializer` on.
  - `interrupt()` and `Command(resume)` for approvals.
  - Built-in limit, retry, fallback, summarization and context-editing middleware.
  - Fake models for unit tests.
- **What the platform owns:**
  - The append-only journal (the source of truth, with admission or outbox rows written before `invoke`).
  - The run queue, workers, one-active-run-per-thread locking, schedules and triggers, which replace Agent Server.
  - The model gateway: the chat model's base URL points at it.
  - The tool gateway: all tools are MCP servers reached through it, and it does policy, secrets, redaction, budget, idempotency dedupe keyed on `run_id` and `tool_call.id`, and journalling.
  - Thin middleware that passes run and requester context and the idempotency key, and maps policy decisions to interrupts or errors.
  - The YAML-spec-to-`create_agent` builder.
  - The Mattermost approval UI driven by `response_schema`.
  - The OTel span processor that redacts before export to Phoenix or Jaeger.
  - Skills loading from the Gitea config repo.
- **Resume procedure:** on a worker crash, re-claim the run from our queue and call `graph.invoke(None, config)`. Finished model and tool tasks are restored from the checkpoint; an in-flight tool call re-runs but is deduped by the gateway; an in-flight model call re-runs, costing tokens but with no side effects, and the gateway can cache by request hash if needed.
- **Main risks:**
  1. **Semantic mismatch:** node-level re-execution means our idempotency must be airtight; a crash-and-resume test gate (M36) is mandatory.
  2. **Release churn and breaking changes in minor versions:** pin exact versions, upgrade on purpose.
  3. **Checkpoint format coupling:** never treat checkpoint tables as the journal; plan to drop and rebuild a thread if a format changes.
  4. **Beta MCP adapter:** wrap it in one module.
  5. **Vendor gravity:** docs, examples and features (async subagents, per-user MCP auth, cron, double-texting) assume Agent Server or LangSmith, so we re-implement those pieces.
  6. **JS durability gap**, if TypeScript is chosen.
  7. **Debugging without LangSmith Studio:** rely on our journal, OTel and `langgraph dev` locally.
  8. **DeepAgents naming and execution defaults:** avoid the harness, or strictly allowlist its middleware.

### Gaps
- Unverified by spike:
  - Middleware and journal-write placement relative to task replay.
  - Per-call header injection in the new `MCPAdapter`.
  - Checkpoint write latency at `durability="sync"` on Postgres 16.
  - End-to-end OTel-only export with redaction.

  Each is a small spike for MS0/MS1 before committing to the framework.
