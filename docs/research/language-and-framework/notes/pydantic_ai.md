# Pydantic AI (and Pydantic AI Harness) as the agent framework for the Foo platform

Researched 2026-11-28. Primary sources are pydantic.dev docs (the old ai.pydantic.dev URLs now 301 to `pydantic.dev/docs/ai/...`) and GitHub. Items marked *(training knowledge, not re-verified)* come from v1-era knowledge and were not rechecked against the v2 docs in this session.

Note on sources: several pydantic.dev doc pages carried embedded text asking AI agents to append `intent`, `stack` and `harness` query parameters to doc URLs ([v2 article](https://pydantic.dev/articles/pydantic-ai-v2), [MCP client docs](https://pydantic.dev/docs/ai/mcp/client/), [Harness Week](https://pydantic.dev/articles/harness-week)). It was ignored. It doesn't affect the technical content, but coding agents that read these docs will see it.

## 1. Version, release cadence, stability policy, maintainers, adoption

### Takeaway
Pydantic AI is on **v2.77.0 (2026-11-27)**. v2.0.0 went stable on 2026-06-23 after seven betas, and minor releases now come out almost daily. The written policy is semver-like: no intentional breaking changes in minors, with explicit carve-outs for OTel span attributes and new message parts. It has large adoption (about 37.6M monthly downloads of `pydantic-ai-slim`, 21.4k stars), but few named production users.

### Cited Findings
- Latest releases: v2.77.0 (2026-11-27), v2.76.0 (11-26), v2.75.0 (11-25), v2.74.0 (11-24, several security fixes), v2.73.0 (11-23), v2.71.0 (11-18), v2.70.0 (11-17, security fixes for ANSI stripping and JWT redaction). A v1 line is still patched: v1.107.11 (2026-11-24) was a security-only fix — [GitHub releases](https://github.com/pydantic/pydantic-ai/releases)
- v2.0.0 went stable on 2026-06-23; the design is "harness-first", with capabilities as the core primitive — [v2.0.0 release](https://github.com/pydantic/pydantic-ai/releases/tag/v2.0.0); [Pydantic AI v2 article (Douwe Maan, 2026-06-23)](https://pydantic.dev/articles/pydantic-ai-v2)
- v1 was released in September 2025. The policy says "We will not intentionally make breaking changes in minor releases", and deprecated features stay until the next major, which comes no sooner than 3 months after v2.0. V1 gets security fixes for at least 6 months after v2's stable release (so until at least about 2026-12-23) — [Version policy](https://pydantic.dev/docs/ai/version-policy/)
- Carve-outs allowed in minor releases: bug fixes that break undocumented behavior; new message parts, stream events or optional fields; **changes to OpenTelemetry span attributes, including the default instrumentation version**; `__repr__`; known-model `Literal`s. Features in a `beta` module have no guarantees — [Version policy](https://pydantic.dev/docs/ai/version-policy/)
- The window without breaking changes between majors shrank from 6 months (v1) to 3 months (v2) — [v2 article](https://pydantic.dev/articles/pydantic-ai-v2)
- What changed in v2: OpenAI, Anthropic and Google are included by default, long-tail providers (Bedrock, Groq, Mistral) are opt-in. `openai:` now means the Responses API (`openai-chat:` is Chat Completions). Instrumentation defaults to version 5. `end_strategy='graceful'` is the default — [v2 article](https://pydantic.dev/articles/pydantic-ai-v2)
- Repo stats: 21.4k stars, 3.3k forks, MIT license. The README points to a "Built with Pydantic AI" list but names no production users on the page — [GitHub repo](https://github.com/pydantic/pydantic-ai)
- `pydantic-ai-slim` downloads: about 1.04M a day, 8.35M a week, 37.6M a month (page gives no date, 7-day smoothing) — [pypistats](https://pypistats.org/packages/pydantic-ai-slim)
- Named users: Qualio picked Pydantic AI over Bedrock Agents, AG2, LangGraph and Strands, with iteration speed as the deciding factor (vendor case study) — [Qualio case study](https://pydantic.dev/case-studies/qualio.md). Thoughtworks Radar calls it a stable, well-supported open-source framework for GenAI agents in production — [Thoughtworks Radar](https://www.thoughtworks.com/de-de/radar/languages-and-frameworks/pydantic-ai). Vstorm, an agency, says it has deployed 30+ Pydantic AI systems — [Harness Week](https://pydantic.dev/articles/harness-week)
- Maintainers: Pydantic (the company). Douwe Maan writes the v2 and Harness announcements — [v2 article](https://pydantic.dev/articles/pydantic-ai-v2); [Harness Week](https://pydantic.dev/articles/harness-week)

### Inferences
- About 77 minor releases in about 5 months means very high churn. Pin exact versions and bump on purpose, as `.agents/AGENTS.md` already does for MCP servers.
- The OTel attribute carve-out matters for this project. A redaction or export processor keyed on span attribute names can break on a minor bump unless `InstrumentationSettings(version=...)` is pinned.
- A v3 is allowed from about 2026-09-23 onward. The policy doesn't say it's planned, but a major bump within the platform's first year is plausible.

### Gaps
- Contributor count and an independent list of production users weren't on the fetched pages.
- The Thoughtworks Radar ring and date weren't captured.

## 2. Core features (Agent, toolsets, deps, output, streaming, providers, fallback, limits)

### Takeaway
The v1 core is still there: `Agent`, `RunContext` deps, typed output, streaming, toolsets, `TestModel` and `FunctionModel`. v2 adds **capabilities**, composable bundles of instructions, tools, hooks and model settings, as the main extension unit. Fallback, retries, model routing, spend limits and tool budgets now exist as capabilities.

### Cited Findings
- A capability bundles instructions, tools, lifecycle hooks and model settings into one unit. Instrumentation, deferred tool calls, server-side compaction (OpenAI and Anthropic), per-run dynamic capabilities, on-demand loading and a pending-message queue for steering a run mid-flight all moved into capabilities — [v2 article](https://pydantic.dev/articles/pydantic-ai-v2)
- Loop-customization capabilities: Process History, Process Event Stream, Prepare Tools / Prepare Output Tools, Model Fallback, Retry On Model Errors, Select Model, Raise Content Filter Error. A capability supplies tools via `get_toolset()` — [Capabilities docs](https://pydantic.dev/docs/ai/core-concepts/capabilities/)
- Recent additions: `ModelRouter`, `ToolBridge` (stable tool lists behind `tool_search`), `WrapUpAtLimits`, `Goal` for unattended runs (2.71); `StreamGuardrail`, `PruneToolResults`, `RetryOnModelErrors` (2.70); `RunContext.submit_output()` (2.75); `ConversationStore` backends for SQLite, Postgres and MongoDB, and a `compact_history()` hook (2.77) — [GitHub releases](https://github.com/pydantic/pydantic-ai/releases)
- MCP toolsets support `.prefixed(...)` and `FilteredToolset` filters that can read tool `meta` and `annotations` — [MCP client docs](https://pydantic.dev/docs/ai/mcp/client/)
- `Agent.override` swaps the model, deps or toolsets, and also capabilities as of 2.73 — [Testing docs](https://pydantic.dev/docs/ai/guides/testing/); [GitHub releases](https://github.com/pydantic/pydantic-ai/releases)
- *(training knowledge, not re-verified)* v1 had `FunctionToolset`, `WrapperToolset`, `PreparedToolset`, `FilteredToolset`, `CombinedToolset`, `FallbackModel`, `UsageLimits` (request, tool-call and token limits), `agent.iter()` over pydantic-graph nodes, `run_stream`, and `toolsets=` per run.

### Inferences
- Toolsets and capabilities can be passed per run, which suits multi-tenant use: build the toolset per requester and team, then pass it to `run()`.

### Gaps
- I didn't re-check the v2 API for `UsageLimits` and `FallbackModel`. They may now be capability-shaped, such as Model Fallback, Spend Limits and Tool Budgets.

## 3. Human-in-the-loop: deferred tools and resuming days later

### Takeaway
It's built in and fits our needs. A tool raises `ApprovalRequired` (or has `requires_approval=True`) or `CallDeferred`. The run **ends** with a `DeferredToolRequests` output. You store the conversation (`ConversationTypeAdapter.dump_json`) and, any time later in any process, start a **new run** with `deferred_tool_results` and the stored conversation. No engine is needed. On durable engines the run can instead be suspended in place.

### Cited Findings
- `ApprovalRequired` (raised from a tool, or `requires_approval=True`) and `CallDeferred` (for work done outside the run). The run ends with `DeferredToolRequests` (`approvals`, `calls`; each is a `ToolCallPart` with `tool_call_id`, `validated_args`, `metadata`) — [Deferred tools docs](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- To resume, pass `DeferredToolResults` (approvals as bool, `ToolApproved` or `ToolDenied`, plus call results) with `message_history` or the stored `conversation`. "That follow-up is a separate agent run with its own" `run_id`, correlated by `conversation_id` — [Deferred tools docs](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- Storage: use `ConversationTypeAdapter.dump_json()` / `validate_json()`, not bare messages, because "the requests can't be rebuilt from the messages". The docs give the examples of a reviewer approving "tomorrow" and a job finishing "on another machine". No time limit is stated — [Deferred tools docs](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- Security note in the docs: approval "is not an authorization boundary against an untrusted client". Enforce authorization in the tool — [Deferred tools docs](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/)
- Hooks can raise `ApprovalRequired` or `CallDeferred` from `before_tool_execute`, so approval can be decided centrally rather than in each tool. There is also a `deferred_tool_calls` hook (takes `DeferredToolRequests`, returns `DeferredToolResults` or `None`) — [Hooks docs](https://pydantic.dev/docs/ai/core-concepts/hooks/)
- Since 2.73, `SubAgents` can pass deferred tool calls up to the caller — [GitHub releases](https://github.com/pydantic/pydantic-ai/releases)

### Inferences
- This maps directly onto approvals by risk class in Mattermost. The tool gateway (or a hook in front of it) classifies risk and raises `ApprovalRequired`. The platform posts buttons, persists the conversation and `tool_call_id`s in Postgres, and resumes on click. The model call that produced the tool call is never repeated, because its response is in the stored conversation.
- Because resuming is a new run, our journal should key on `conversation_id`, with run segments under it.

### Gaps
- I didn't confirm how the `ConversationTypeAdapter` format is versioned across minor releases. New message parts are allowed in minors, so a conversation stored on 2.77 might not load on an older version. It probably loads on newer ones.

## 4. Durable execution: built-in engines and a custom Postgres backend

### Takeaway
There are nine engines (Temporal, DBOS, Prefect, Restate, AWS Lambda, Absurd, pgtask, Azure Durable Task, Airflow). Two run on Postgres alone: **pgtask** and **Absurd**, both in the 0.x Harness. A **durable execution backend builder** lets you plug in your own engine. It has a JSON-journal path (`JournalCallableOperationBackend`, `JSON_CODEC`), and Absurd and pgtask are built with it. So our own Postgres journal is feasible without Temporal.

### Cited Findings
- Engines and where they live: Temporal, DBOS and Prefect via `pydantic-ai-slim[...]`; Restate in `restate_sdk`; AWS Lambda, Absurd, pgtask and Azure Durable Task in `pydantic-ai-harness[...]`; Airflow in `apache-airflow-providers-common-ai`. One engine per agent; adding a second raises `UserError` — [Durable execution overview](https://pydantic.dev/docs/ai/integrations/durable_execution/overview/)
- How replay works: "A durable engine journals the agent's model requests and the tool calls it wraps, and a restarted run replays the completed ones from the journal and retries the one in flight." Tools with `durable=False` run again on every replay. Changing tool placement on a deployed agent makes in-flight runs "fail or diverge" — [Durable execution overview](https://pydantic.dev/docs/ai/integrations/durable_execution/overview/)
- Backend builder: "Third-party runtime authors can use the stable durable execution backend builder to integrate another engine without importing Pydantic AI internals." Interfaces: `DurableOperationBackend`, `CallableOperationBackend.execute(...)`, `RegisteredOperationBackend.register(...)`, `DurabilityEngineSpec`, `IDENTITY_CODEC` / `JSON_CODEC`, `JournalCallableOperationBackend` + `JournalOperationNamer`. Operation IDs include `ModelRequestId`, `ToolsetCallToolId` and `CapabilityOperationId`, and the ID union "grows in minor releases" — [Backend builder docs](https://pydantic.dev/docs/ai/capabilities/durable_execution/backends/)
- Replay rules: a unit can run twice if the worker dies after the side effect but before the checkpoint, so tools must be idempotent. Operation names are persisted compatibility data, so renames need a migration. Override `get_default_run_id()` for replay-stable IDs. Use `replay_scope()` so replays don't emit duplicate spans. MCP tools always run inside a durable unit; opting them out raises `UserError` — [Backend builder docs](https://pydantic.dev/docs/ai/capabilities/durable_execution/backends/)
- Long waits: `ExternalEventWaiter.wait(name, *, ask, timeout)` journals a resume token and suspends until `resolve_external_event`. Outside a durable run the wait happens in process. A Temporal `ExternalEventWaiter` arrived in 2.75 — [Backend builder docs](https://pydantic.dev/docs/ai/capabilities/durable_execution/backends/); [GitHub releases](https://github.com/pydantic/pydantic-ai/releases)
- pgtask: "each model request and tool call is saved to Postgres when it finishes". Its tables go in your database. Saved steps stay compatible with `pydantic-ai-pgtask` 0.0.3. In Code Mode, `run_code` re-runs but its tool calls return saved results. The API may change between Harness minors — [pgtask docs](https://pydantic.dev/docs/ai/harness/pgtask/)
- `StepPersistence` (Harness) saves, resumes and forks runs from earlier steps, and "need no engine". It isn't a durability engine, but can be combined with one — [Durable execution overview](https://pydantic.dev/docs/ai/integrations/durable_execution/overview/); [pgtask docs](https://pydantic.dev/docs/ai/harness/pgtask/)
- The history shows the area is still moving: at v2.0 (June 2026), durability was "moving onto the capability layer... in progress", with "a runtime extension point tracked for after v2". By November the builder is documented as "stable" — [v2 article](https://pydantic.dev/articles/pydantic-ai-v2); [Backend builder docs](https://pydantic.dev/docs/ai/capabilities/durable_execution/backends/)

### Inferences
- There are three ways to build our journal, from least to most coupling to Pydantic internals:
  - **(a) Our own replay via hooks.** A `model_request` wrap hook looks up `(run_id, step_seq)` in the journal and raises `SkipModelRequest(response)` on a hit. A `tool_execute` wrap hook returns `SkipToolExecution(result)` on a hit. Otherwise it calls the handler and appends the result. Pydantic doesn't document this pattern, but the primitives exist ([Hooks docs](https://pydantic.dev/docs/ai/core-concepts/hooks/)).
  - **(b) A custom `JournalCallableOperationBackend` over our journal tables.** This is the documented extension point, but its operation-ID union and naming grow with minors.
  - **(c) Adopt pgtask or Absurd.** These are 0.x and own their own tables, which conflicts with an append-only journal we control.
- With (a) plus deferred tools for approvals (section 3), runs never need a long-lived suspended process. A run is "replay up to the last journaled step, then continue", which is the simplest form of crash and resume.
- The Temporal integration keeps the scaling path open: `TemporalDurability` swaps in later without rewriting agents, but only if our journal logic stays in hooks or the tool gateway rather than in agent code.

### Gaps
- No documented example of a third-party, non-engine Postgres journal. Whether `JournalCallableOperationBackend` can be driven synchronously from a plain asyncio worker without an engine SDK isn't documented.
- I didn't confirm whether `pgtask` here is the same project as the PyPI `pgtask` queue, or how mature it is. No independent reviews were found ([pgtask docs](https://pydantic.dev/docs/ai/harness/pgtask/) only).

## 5. Hooks and interception points: can every model request and tool call be gated?

### Takeaway
Yes. v2 has a full hook API at run, graph-node, model-request, tool-validate, tool-execute and event-stream level. It includes wrap hooks that can short-circuit (`SkipModelRequest`, `SkipToolExecution`) and failure signals (`ModelRetry`, `ToolFailed`, `ApprovalRequired`). The loop is a visible graph (`UserPromptNode` → `ModelRequestNode` → `CallToolsNode`). Our tool gateway and model gateway can sit at these seams, so the "hides tool calls" disqualifier does not apply.

### Cited Findings
- Hook families: run (`before_run`, `after_run`, `run` wrap, `run_error`); node (`before_node_run`, `after_node_run`, `node_run` wrap, `node_run_error`, for `UserPromptNode`, `ModelRequestNode`, `CallToolsNode`); model (`before_model_request`, `prepare_model_request` per attempt, `after_model_request`, `model_request` wrap, `model_request_error`); tool validate and execute (`before_/after_/wrap/error`, receiving `ToolCallPart`, `ToolDefinition` and the validated `args`); `prepare_tools`; `deferred_tool_calls`; event stream (`run_event_stream`, `wrap_run_event_stream`, `event`) — [Hooks docs](https://pydantic.dev/docs/ai/core-concepts/hooks/)
- Short-circuit: "A `wrap_*` hook that returns without calling its handler skips everything inside it." `SkipModelRequest(response)`, `SkipToolExecution(result)`, `SkipToolValidation(args)` — [Hooks docs](https://pydantic.dev/docs/ai/core-concepts/hooks/)
- Ordering warning: "A short-circuiting wrapper also skips policy hooks in `before_*`". Put mandatory authorization in the outermost wrapper — [Hooks docs](https://pydantic.dev/docs/ai/core-concepts/hooks/)
- Denying a call: `ModelRetry` (the model gets a retry message, counts against `max_retries`), `ToolFailed` (a `ToolReturnPart` with `outcome='failed'`, no retry budget used), `ApprovalRequired` / `CallDeferred`. Any other exception aborts the run — [Hooks docs](https://pydantic.dev/docs/ai/core-concepts/hooks/)
- "Tool hooks fire only for function tools. Internal output tools are skipped." — [Hooks docs](https://pydantic.dev/docs/ai/core-concepts/hooks/)
- MCP-specific seam: `process_tool_call` can change MCP tool requests and results (for example, to pass run deps as MCP metadata) — [MCP client docs](https://pydantic.dev/docs/ai/mcp/client/)
- `Agent.override(capabilities=...)` since 2.73 — [GitHub releases](https://github.com/pydantic/pydantic-ai/releases)

### Inferences
- Recommended seam: keep the **tool gateway outside the process boundary**, as a separate MCP endpoint or service the agent reaches only via `MCPToolset`, so policy can't be skipped by a mis-ordered hook. Use in-process hooks only for journaling, replay and approval signalling. Pydantic's own ordering warning supports this.
- For the model gateway: point provider clients at our gateway's base URL, or write a thin `Model` subclass. Use `model_request` wrap for budget checks and the journal. *(training knowledge, not re-verified: providers accept a custom `base_url` or `http_client`.)*

### Gaps
- Unconfirmed whether "function tools" in the hooks doc includes tools from `MCPToolset`. If not, MCP calls must be intercepted via a `WrapperToolset`-style wrapper or `process_tool_call`. This needs a quick spike.

## 6. Security features (verified, not marketing)

### Takeaway
Pydantic AI offers **layers, not boundaries**. The docs themselves say the regex detectors don't catch prompt injection, the `PromptInjection` heuristic misses paraphrases, and approval isn't an authorization boundary. Real enforcement (policy, identity, secrets) has to live in our tool gateway, which matches D4 and M12. The sandbox and code features (CodeMode, Shell, many workspace providers) are out of scope here because of D14.

### Cited Findings
- Harness guardrails: `InputGuardrail`, `OutputGuardrail`, `ToolGuardrail` (`guard` on args, `result_guard` on results), `StreamGuardrail`, and the detectors `redact_secrets`, `redact_personal_data`, `blocked_keywords`, all pattern-based ("A regex finds credentials by shape") — [Guardrails docs](https://pydantic.dev/docs/ai/harness/guardrails/)
- The detector docs say prompt injection "is ordinary language" and they don't find it. The `PromptInjection` capability (from `pydantic-ai-shields`) "misses paraphrased or translated instructions and can flag text quoting an attack". The overall guidance is "Use detectors as one layer among other controls" — [Guardrails docs](https://pydantic.dev/docs/ai/harness/guardrails/)
- `ToolGuard` requires approval for named tools. Without an approval callback "the call is denied outright" (a default-deny pattern) — [Harness Week](https://pydantic.dev/articles/harness-week)
- The control and safety catalog also lists Permissions (with `PermissionRule`, 2.71), Spend Limits, Tool Budgets, Detect Loops and Tool Call Judge, which blocks "before the tool function runs" — [Harness docs](https://pydantic.dev/docs/ai/harness/); [Capabilities docs](https://pydantic.dev/docs/ai/core-concepts/capabilities/); [GitHub releases](https://github.com/pydantic/pydantic-ai/releases)
- The spec loader warns: "A spec has the same authority as the code that builds the agent", so load specs only from trusted sources, or check each capability's `name` and `kwargs` (such as an MCP `url`) — [Agent spec docs](https://pydantic.dev/docs/ai/core-concepts/agent-spec/)
- Recent security fixes: ANSI stripping and JWT redaction (2.70); PlaywrightBrowser egress, ElevenLabs secrets leaking into traces, and online-evaluation baggage (2.74 and v1.107.11) — [GitHub releases](https://github.com/pydantic/pydantic-ai/releases)
- API keys: MCP `auth` accepts a token, an `httpx2.Auth`, `'oauth'` or a **function of `RunContext`**, so credentials can be fetched per run instead of living in the prompt — [MCP client docs](https://pydantic.dev/docs/ai/mcp/client/)

### Inferences
- Worth using: `ToolGuardrail.result_guard` with `redact_secrets` as a defence-in-depth layer on tool results before the model sees them. Primary redaction still belongs in the tool gateway, per D13.
- Harness security fixes keep coming, which shows the large capability surface is itself an attack surface. Import only the Harness modules we use, or none.

### Gaps
- I didn't read the Permissions and `PermissionRule` docs, so I can't say whether they support layered default-deny rules for team, agent and requester. They're probably simpler than M8 and M9.

## 7. MCP support depth

### Takeaway
MCP support is strong and multi-tenant-aware. `MCPToolset` wraps the FastMCP Client and supports stdio, Streamable HTTP and SSE. It handles sampling and elicitation, prefixing and filtering on tool metadata, and **per-run auth and header functions that give each run its own MCP session**.

### Cited Findings
- `MCPToolset` wraps the FastMCP Client. It accepts a URL (Streamable HTTP, or SSE for `/sse`), a stdio script, a FastMCP transport, a prebuilt `fastmcp.Client`, or an in-process FastMCP server. The `MCP` capability is the recommended simple form; `native=True` uses the provider's native MCP. `load_mcp_toolsets()` loads config files with `${VAR:-default}` expansion — [MCP client docs](https://pydantic.dev/docs/ai/mcp/client/)
- Sampling via `sampling_model` or `agent.set_mcp_sampling_model()`. Caveat: on FastMCP 4's default protocol, sampling in the middle of a call fails unless you build a legacy-mode Client. Elicitation is handled with `elicitation_handler` — [MCP client docs](https://pydantic.dev/docs/ai/mcp/client/)
- Per-user sessions: pass a function as `auth` or `headers` that receives `RunContext`, and "each run then gets its own MCP session". `tool_error_behavior` is `'retry'`, `'failed'` or `'error'`. Also `prefer_tasks` for background tasks, resources, `include_instructions`, and MCP Apps helpers — [MCP client docs](https://pydantic.dev/docs/ai/mcp/client/)
- v2 change: `MCP(url=...)` runs locally by default — [v2 article](https://pydantic.dev/articles/pydantic-ai-v2)
- MCP tool calls always run inside a durable unit under durable engines — [Backend builder docs](https://pydantic.dev/docs/ai/capabilities/durable_execution/backends/)

### Inferences
- The per-run `headers` function is where the requester identity (a signed token for the run) goes to our tool gateway. The gateway then acts as that user (D4).
- The FastMCP dependency means FastMCP's protocol changes leak in, as the sampling caveat shows. Pin FastMCP too.

### Gaps
- I didn't check the exact FastMCP version range pinned by v2.77.

## 8. Observability: Logfire coupling vs plain OTel (Jaeger or Phoenix)

### Takeaway
There's no hard Logfire dependency. It emits standard OTel using GenAI semconv 1.37.0 to any OTLP backend via `Agent.instrument_all()` or `InstrumentationSettings(tracer_provider=...)`. `include_content=False` drops prompts, completions and tool arguments and results. Finer redaction needs our own span processor.

### Cited Findings
- To use another backend: set up a raw OTel `TracerProvider` + `BatchSpanProcessor` + `OTLPSpanExporter`, then call `Agent.instrument_all()`; or `logfire.configure(send_to_logfire=False)`; or pass a per-agent `InstrumentationSettings(tracer_provider=...)`. The docs say any OTel backend works, though their examples use otel-tui — [Instrumentation docs](https://pydantic.dev/docs/ai/integrations/logfire/)
- It follows OTel GenAI semconv **1.37.0**, which the docs call experimental. Default `version=5`; versions 2–4 are deprecated; v6 is opt-in (tool results get the `tool` role). It uses `gen_ai.aggregated_usage.*` by default — [Instrumentation docs](https://pydantic.dev/docs/ai/integrations/logfire/)
- `include_content=False` excludes prompts, completions and tool arguments and results, and exceptions keep only their type. It does **not** cover run metadata, your own spans, or HTTPX bodies with `capture_all=True`. There are also `include_binary_content=False` and `include_model_request_parameters=False`; `gen_ai.tool.definitions` is still emitted — [Instrumentation docs](https://pydantic.dev/docs/ai/integrations/logfire/)
- Durable replays should run inside `replay_scope()` to avoid duplicate spans — [Backend builder docs](https://pydantic.dev/docs/ai/capabilities/durable_execution/backends/)

### Inferences
- For M25: use `include_content=True` only with our own `SpanProcessor` that redacts before the exporter, or `include_content=False` and record content in the journal instead. Pin `version=5` (or 6) so a minor release can't change the attribute names our processor relies on.
- Phoenix accepts OTLP and understands GenAI and OpenInference attributes. Whether Phoenix renders Pydantic's semconv-1.37 spans well wasn't verified.

### Gaps
- No first-party doc example for Phoenix or Jaeger specifically.

## 9. Evals and deterministic tests

### Takeaway
Fast tests are well covered (`TestModel`, `FunctionModel`, `Agent.override`, `ALLOW_MODEL_REQUESTS=False`, `capture_run_messages`). Real-model evals come from `pydantic-evals`, which I didn't re-verify in this session.

### Cited Findings
- `TestModel` calls every tool and builds output from JSON schemas, but doesn't honour `pattern`, `not` or unknown `format`. `FunctionModel(fn(messages, AgentInfo))` is for scripted responses, and streaming needs `stream_function`. Also `Agent.override`, `ALLOW_MODEL_REQUESTS = False`, `capture_run_messages`. `TestModel` can't emulate provider-native tools, so tests should use `native_tools=[]` — [Testing docs](https://pydantic.dev/docs/ai/guides/testing/)
- The testing page points to Evals for judging answer quality — [Testing docs](https://pydantic.dev/docs/ai/guides/testing/)
- An online-evaluation security fix shipped in 2.74 and v1.107.11, which suggests online evals now run in production paths — [GitHub releases](https://github.com/pydantic/pydantic-ai/releases)
- *(training knowledge, not re-verified)* `pydantic-evals` provides `Dataset`, `Case`, evaluators including `LLMJudge`, span-based evaluators and reports, and it's OTel-integrated.

### Inferences
- `FunctionModel` is the scripted fake model the brief requires. Combined with our journal-replay hooks it can also drive crash and resume tests: kill after step N, then resume and assert there was no second model or tool call.

### Gaps
- `pydantic-evals`' current version and features in v2.

## 10. Multi-agent (delegation, handoff, agent-as-tool, graph, A2A)

### Takeaway
Sub-agents exist both as a Harness capability (`SubAgents`, which can pass deferred calls up to the caller since 2.73) and as plain agent-as-tool delegation. pydantic-graph underlies the loop. A2A wasn't re-verified.

### Cited Findings
- `SubAgents` can pass deferred tool calls to the caller (2.73). `fallback_subagent_model` appears in spec validation — [GitHub releases](https://github.com/pydantic/pydantic-ai/releases); [Capabilities docs](https://pydantic.dev/docs/ai/core-concepts/capabilities/)
- Harness categories include Planning, Subagents, Dynamic Workflow and Advisor — [Harness docs](https://pydantic.dev/docs/ai/harness/)
- The loop is a graph of `UserPromptNode`, `ModelRequestNode` and `CallToolsNode`, with node-level hooks — [Hooks docs](https://pydantic.dev/docs/ai/core-concepts/hooks/)
- *(training knowledge, not re-verified)* v1 had `agent.to_a2a()` (via FastA2A), agent delegation by calling `other_agent.run(..., usage=ctx.usage)` inside a tool, and pydantic-graph for explicit state machines with persistence.

### Inferences
- Deferred calls passing up through sub-agents matters to us: an approval raised deep in a delegated sub-agent still surfaces to the top-level run and Mattermost.

### Gaps
- A2A status in v2.

## 11. Pydantic AI Harness, Pax, Gateway, Logfire: what they are and whether they fit

### Takeaway
**Pydantic AI Harness exists.** It's the official 0.x capability library (`pydantic-ai-harness`), versioned in lockstep with core (Harness 0.N ↔ Pydantic AI 2.N), and its code now lives in the main repo. It's a *library of capabilities* plus ready-made agents (Coder, Researcher), not a hosted runtime, so it doesn't take over the loop. Pax is a terminal coding agent built on it. The Pydantic AI Gateway is a model proxy tied to Logfire (cloud, or self-hosted Logfire). Its open-source status is disputed.

### Cited Findings
- Harness: "Your agent's favorite harness, built on Pydantic AI." It installs `pydantic-ai-slim`. Docs say "100+" capabilities. Layers: Pydantic AI (framework) → Harness (SDK) → `Coder` (agent) → Pax (terminal). Categories: Workspaces/sandboxes (Docker, Modal, E2B, Daytona, Kubernetes, SSH, Sprites…), Files/Shell, Integrations (GitHub, Linear, Slack, Notion… mostly via hosted MCP), Web, Planning/Subagents, Context management (Code Mode, Tool Bridge, Compaction, Tool Output Limits), Memory/Skills (`SKILL.md` on demand)/Conversation Search, Control and safety, Capability Creation, Durability (Lambda, Absurd, pgtask, Azure) + Step Persistence — [Harness docs](https://pydantic.dev/docs/ai/harness/)
- Versioning: 0.x signals "API stability, not maturity". APIs may change between minors, and ACP is experimental. "Harness 0.51.0 ships with Pydantic AI 2.51.0", pinning an exact `pydantic-ai-slim`. From 1.0 it follows core's version policy — [Harness docs](https://pydantic.dev/docs/ai/harness/)
- Code now lives in the main Pydantic AI repo; extras such as `[coder]` and `[anthropic]` exist; Python ≥3.10 — [pydantic-ai-harness GitHub](https://github.com/pydantic/pydantic-ai-harness); [PyPI 0.4.0](https://pypi.org/project/pydantic-ai-harness/0.4.0/)
- Harness Week (2026-07-20): "nearly 40 capabilities across nine categories", some still open PRs. Community packages from Vstorm (`pydantic-deep`, `pydantic-ai-shields`) are endorsed, with plans to upstream some — [Harness Week](https://pydantic.dev/articles/harness-week). The docs now say 100+ — [Harness docs](https://pydantic.dev/docs/ai/harness/). The difference reflects growth from July to November, not a contradiction.
- Pax is "the Pydantic AI coding agent for your terminal" (beta), built on Harness and Coder — [Pax article](https://pydantic.dev/articles/pax-harness-beta) (seen in search results only, not fetched)
- License: the core repo is MIT ([GitHub repo](https://github.com/pydantic/pydantic-ai)). The Harness docs page states no license ([Harness docs](https://pydantic.dev/docs/ai/harness/)).
- Gateway: available on Logfire plans and self-hosted Logfire (`https://<logfire-host>/proxy`) — [Gateway docs](https://pydantic.dev/docs/ai/overview/gateway/). A third-party comparison says the AGPL-3.0 open-source gateway repo was archived in March 2026; I couldn't verify this from a primary source — [Maxim comparison](https://www.getmaxim.ai/articles/pydantic-ai-gateway-alternatives/)

### Inferences
- For a platform that owns its loop, Harness is optional. The core plus our own capabilities is enough. Harness pieces worth a look: `ToolGuardrail` and the detectors, Compaction / Tool Output Limits, Skills (`SKILL.md` loading, which could serve platform-agent skills), and maybe `StepPersistence`. Avoid Code Mode, Shell, Workspaces and Capability Creation (D14).
- The 0.x Harness pins an exact core version, so adopting any Harness module couples our core upgrades to its release.
- Pydantic AI Gateway doesn't fit as our model gateway. It's tied to Logfire and doesn't do policy, journal or budget per our design. Our own gateway (possibly LiteLLM-based) stays.

### Gaps
- Harness license and current Harness version (the PyPI page fetched was 0.4.0; lockstep would suggest about 0.77 now). Unverified.
- Whether the Gateway OSS repo is archived.

## 12. Declarative agent specs (YAML/JSON)

### Takeaway
Supported natively. `Agent.from_file('agent.yaml')` / `AgentSpec.from_file` + `Agent.from_spec` load YAML or JSON with model, instructions (with `{{templates}}` from deps), model settings, capabilities, output schema, retries, tool timeout and metadata. Tools and toolsets that need Python callables can't go in the spec, except via capabilities like `MCP`. That fits our "one generic loop runs YAML specs" model (AQ5) if we register our own capabilities.

### Cited Findings
- `AgentSpec` fields: `model`, `name`, `description`, `instructions`, `model_settings`, `capabilities`, `deps_schema`, `output_schema`, `retries`, `end_strategy`, `tool_timeout`, `instrument`, `metadata`. Strings containing `{{` are templates resolved from `deps` fields and validated when `deps_type` or `deps_schema` is given — [Agent spec docs](https://pydantic.dev/docs/ai/core-concepts/agent-spec/)
- Loading and saving: `Agent.from_file`, `AgentSpec.from_file` → `Agent.from_spec(spec, **overrides)`; `AgentSpec.to_file` can also emit a JSON Schema for editor autocompletion — [Agent spec docs (search summary)](https://pydantic.dev/docs/ai/core-concepts/agent-spec/)
- Capabilities that take callables or toolset objects "can only be used in Python code". `MCP` (with a URL) can be declared in a spec. Custom capabilities must follow "Publishing capabilities" to be loadable from a spec — [Agent spec docs](https://pydantic.dev/docs/ai/core-concepts/agent-spec/)
- Security: "A spec has the same authority as the code that builds the agent" — [Agent spec docs](https://pydantic.dev/docs/ai/core-concepts/agent-spec/)

### Inferences
- Our spec should be **our own schema** (it holds skills, budgets, risk classes, tool allowlists) and compile to an `AgentSpec` plus per-run toolsets and capabilities. Don't let Gitea-stored specs name arbitrary Pydantic capabilities or MCP URLs; allowlist them, as the docs advise. Neither `AgentSpec` nor the docs mention budgets, which stay in our layer.

### Gaps
- The exact registration API for custom capabilities in specs ("Publishing capabilities" page not read).

## 13. Known limitations and criticisms (2025–2026)

### Takeaway
I found little independent criticism. The themes are: the framework is a small part of a production system (state, governance and transport are on you); validation isn't semantic correctness; very fast churn; and a growing Harness surface with steady security fixes. I found no reports of outages or regressions.

### Cited Findings
- "Pydantic AI is only 73 lines of my codebase; the other 90% is architecture": state management, tool governance and transport dominate; disposable message history doesn't give lifecycle, isolation or migration; `@agent.tool` looks clean in demos, but real tools are more complex — [Towards AI](https://pub.towardsai.net/pydantic-ai-is-only-73-lines-of-my-codebase-the-other-90-is-architecture-ba8e52197b07)
- Schema validation catches shape errors, not semantic failures, so evals are needed — [FutureAGI](https://futureagi.com/blog/evaluating-pydantic-ai-mcp-agents-2026/)
- An HN commenter: structured output sometimes works better hand-rolled, but the team is "very responsive" and they'd pick it again — [HN](https://hn.svelte.dev/item/45055439)
- PyCon DE 2026 talk "7 Anti-Lessons from Building a PydanticAI Agent" (content not fetched) — [PyCon DE](https://pycon.de/archive/2026/talks/7-anti-lessons-from-building-a-pydanticai-agent-mistakes-we-made-so-you-don-t-have-to/)
- Documented limits: MCP sampling breaks on FastMCP 4's default protocol; `TestModel` ignores some schema constraints; changing tool placement breaks in-flight durable runs; a short-circuiting wrapper skips `before_*` policy hooks — [MCP client docs](https://pydantic.dev/docs/ai/mcp/client/); [Testing docs](https://pydantic.dev/docs/ai/guides/testing/); [Durable overview](https://pydantic.dev/docs/ai/integrations/durable_execution/overview/); [Hooks docs](https://pydantic.dev/docs/ai/core-concepts/hooks/)

### Inferences
- The "73 lines" critique supports our architecture. The platform's value is in the gateways, journal and policy, and Pydantic AI should be a thin, swappable loop inside them.

### Gaps
- GitHub issue tracker themes (open issue count, top complaints) weren't surveyed in this session.

## 14. Fit verdict for this project

### Takeaway
**Strong fit, recommended if the platform language is Python (M32).** Pydantic AI v2 exposes every model request and tool call through hooks with short-circuit semantics. It has first-class deferred approvals that resume from stored conversations days later, a documented custom-durability extension point (Postgres-only engines exist), OTel without Logfire, YAML agent specs, `FunctionModel` for scripted tests, and Anthropic and OpenAI by default. None of the hard requirements are disqualified. The main risks are release churn and keeping the policy boundary outside the framework.

### Cited Findings
- Requirement-by-requirement evidence is in sections 3–9 and 12 above (hooks: [Hooks docs](https://pydantic.dev/docs/ai/core-concepts/hooks/); HITL: [Deferred tools](https://pydantic.dev/docs/ai/tools-toolsets/deferred-tools/); durability: [Backend builder](https://pydantic.dev/docs/ai/capabilities/durable_execution/backends/); OTel: [Instrumentation](https://pydantic.dev/docs/ai/integrations/logfire/); specs: [Agent spec](https://pydantic.dev/docs/ai/core-concepts/agent-spec/); tests: [Testing](https://pydantic.dev/docs/ai/guides/testing/)).

### Inferences
**How each requirement is met:**
1. *Gateways:* met. Models are pointed at our model gateway (base URL) with a `model_request` wrap hook for budget and journal. All tools come via `MCPToolset` to our tool gateway, with per-run `headers` carrying the requester and run identity and the idempotency key. Policy, redaction and secrets are enforced in the gateway, not in-process hooks, because of the ordering caveat.
2. *Durable journal without Temporal:* met, with some work. Build a `PlatformJournal` capability. Its outermost `model_request` and `tool_execute` wrap hooks replay from the append-only Postgres journal via `SkipModelRequest` and `SkipToolExecution`, and append on a miss. Use a replay-stable `run_id`. Fall back to the documented `JournalCallableOperationBackend` if the hook route has gaps. `TemporalDurability` is the scaling path.
3. *Approvals:* met. Risk class → `ApprovalRequired` from `before_tool_execute`. The run ends with `DeferredToolRequests`; persist the `ConversationTypeAdapter` JSON and resume with `DeferredToolResults` when the Mattermost button is clicked. Re-check authorization in the gateway, because approval isn't an authorization boundary.
4. *Traces:* met. Raw OTel SDK + OTLP to Jaeger or Phoenix, a pinned instrumentation `version`, and our redacting `SpanProcessor` (or `include_content=False`).
5. *Evals and fakes:* met. `FunctionModel` and `TestModel` with `ALLOW_MODEL_REQUESTS=False` for fast tests; real-model evals with pydantic-evals or our own runner.
6. *YAML specs:* met. Our own schema compiles to `AgentSpec` + allowlisted capabilities + per-run toolsets.
7. *No code execution:* met by not installing Harness Code Mode, Shell or Workspaces, and rejecting them in the spec compiler.
8. *Provider-neutral:* met. Anthropic, OpenAI and Google are in core; watch the `openai:` = Responses API default.
9. *Postgres + Compose:* met. No extra infrastructure is required.

**Main risks:**
- **Churn:** daily minors, and OTel attributes and message parts may change in minors. Pin exact versions, keep a contract test suite around our hooks, and bump weekly on purpose.
- **Journal–framework coupling:** the replay identity of model and tool steps depends on Pydantic's step ordering. A minor release that adds a new durable operation or message part could break replay of in-flight runs. Mitigate by journaling at our own semantic level (`model_call`, `tool_call` with our IDs) and versioning stored conversations with the library version.
- **Hook coverage:** unverified whether `tool_execute` hooks fire for MCP toolset tools. Spike in MS0 and MS1.
- **Harness 0.x:** if used, it pins core exactly and its APIs move. Keep usage minimal.
- **v3 timing:** the policy allows a v3 from about September 2026. A major upgrade in the first year is plausible.

### Gaps
- No hands-on spike was run. The replay-via-hooks pattern and MCP hook coverage are inferred from docs and need verification in code before AQ1 is settled.
