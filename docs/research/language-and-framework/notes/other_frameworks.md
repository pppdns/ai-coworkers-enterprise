# Other agent frameworks and SDKs for the platform's agent loop (excluding Pydantic AI and LangGraph/LangChain)

Research date: 2026-11-28. Repo stats (stars, license, last push, latest releases) were pulled live from the GitHub API, PyPI JSON, pypistats.org (last-month downloads) and the npm registry on 2026-11-28 unless noted. Items marked "(training knowledge, not re-fetched)" come from docs I know but did not re-open in this session; the report writer should treat them as likely but unverified.

Fit criteria used throughout (from the project brief): R1 every model call via our model gateway and every tool call via our tool gateway (policy, idempotency key, redaction, budget, journal), no hidden internal loop; R2 durable Postgres journal, replay finished steps, multi-day approval waits; R3 OTel to Jaeger/Phoenix; R4 evals with real and scripted fake models; R5 declarative YAML specs, one generic loop; R6 no code execution; R7 Anthropic + OpenAI at least; R8 self-hosted Postgres 16 + Docker Compose, no paid SaaS.

## OpenAI Agents SDK (Python and TypeScript)

### Takeaway
The most widely used general agent SDK after LangChain, MIT-licensed, with real per-step hooks, tool approval with serializable `RunState`, and first-party extras for LiteLLM, any-llm, Temporal and DBOS. Its weaknesses for us: it is still pre-1.0 on PyPI with a 1.0 rewrite in alpha, tracing defaults to OpenAI's hosted dashboard, and its "durability" is either snapshot-on-interrupt (`RunState`) or delegated to an external engine. A credible Python option if wrapped in DBOS; the TS port lags.

### Cited Findings
- Versions: Python `openai-agents` 0.26.0 on PyPI (2026-11-24); a `v1.0.0-alpha.1`/`alpha.2` line exists only as GitHub releases (2026-11-20/23); TS `@openai/agents` 0.22.0 (2026-11-12) — GitHub/PyPI/npm API, 2026-11-28. Stars: Python 30.9k, JS 4.0k; MIT — GitHub API.
- Downloads last month: `openai-agents` ~20.3M (PyPI), `@openai/agents` ~10.2M (npm) — [pypistats](https://pypistats.org/api/packages/openai-agents/recent), npm API.
- 1.0 alpha.1 notes: adds Codex as an opt-in model provider (`CodexProvider`), wheels only on GitHub Releases, and migration from `Agent.run()`/`Session.submit()` (0.24.0-alpha.8) back to `Runner.run()`/`Runner.run_streamed()`; a fresh session is needed for history — [GitHub release v1.0.0-alpha.1](https://github.com/openai/openai-agents-python/releases/tag/v1.0.0-alpha.1). Red flag: API churn ahead of 1.0.
- April 2026 update aimed at enterprises (safer agents, sandboxes) — [TechCrunch, 2026-04-15](https://techcrunch.com/2026/04/15/openai-updates-its-agents-sdk-to-help-enterprises-build-safer-more-capable-agents/).
- Per-step interception: `call_model_input_filter` runs right before each model call and must return `ModelInputData`; `session_input_callback` merges history; tool input guardrails run immediately before execution (after approval by default, `pre_approval_tool_input_guardrails` changes this); `tool_error_formatter` customises rejections — [Running agents docs](https://openai.github.io/openai-agents-python/running_agents/).
- Durable integrations listed in the official docs: Dapr, Temporal, Restate, DBOS ("needs only a SQLite or Postgres database") — [Running agents docs](https://openai.github.io/openai-agents-python/running_agents/).
- Packaging confirms extras: `litellm>=1.83.0`, `any-llm-sdk>=1.11.0`, `temporalio==1.34.0` (exact pin) — PyPI `requires_dist`, 2026-11-28. Temporal ships a separate `temporalio-openai-agents` 2.0.0 (2026-11-17) — [Cadenya comparison](https://cadenya.com/other-content/durable-execution-for-ai-agents).
- HITL: `needs_approval=True` or an async predicate on `function_tool`, `Agent.as_tool`, shell/patch tools; MCP servers use `require_approval`. Pauses surface as `RunResult.interruptions` (`ToolApprovalItem`); `result.to_state()` → `RunState.to_json()/to_string()`; restore with `RunState.from_json()`; `state.approve()/reject()` then `Runner.run(agent, state)` — [Human-in-the-loop docs](https://openai.github.io/openai-agents-python/human_in_the_loop/).
- The same page warns that `from_json` does not authenticate the snapshot, recommends storing an agent/SDK version marker for multi-day approvals, and says resuming an older approved snapshot after a crash can re-execute a side-effecting tool, so tools need stable idempotency keys — [Human-in-the-loop docs](https://openai.github.io/openai-agents-python/human_in_the_loop/).
- Sessions: SQLAlchemy, SQLite, encrypted, Redis, MongoDB, Dapr session backends — [Running agents docs](https://openai.github.io/openai-agents-python/running_agents/).
- Tracing is on by default and exports to OpenAI's traces dashboard; `add_trace_processor()` / `set_trace_processors()` / `set_tracing_disabled()` replace or add processors; OTel export is via third-party processors (Logfire, OpenInference/Arize) — [Tracing docs](https://openai.github.io/openai-agents-python/tracing/) (training knowledge, not re-fetched).

### Inferences
- R1: good. Model calls can be routed by implementing the `Model`/`ModelProvider` interface (or LiteLLM/any-llm against our gateway); tools are plain functions/MCP servers we control, so a tool-gateway wrapper is straightforward. Handoffs and agents-as-tools add hidden control flow we would likely not use.
- R2: `RunState` is a snapshot, not a journal; crash mid-turn loses in-flight work. Needs DBOS/Temporal for step-level replay. DBOS integration fits R8 directly.
- R3: must disable the default OpenAI exporter (data-policy risk) and add an OpenInference/OTel processor.
- R7: provider-neutral through extras, but features like hosted tools, Responses-API conversation state and the new Codex provider are OpenAI-first.
- TS version (0.22) lags Python in integrations; prefer Python if choosing this SDK.

### Gaps
- Whether 1.0 final will keep the 0.x `Runner` API stable, and its release date: only alpha notes exist.
- Exact behaviour of the DBOS integration (which calls become steps, whether streaming is supported): vendor material only.

## Google ADK (Python, Go, Java, TypeScript)

### Takeaway
Mature, fast-moving, Apache-2.0, with explicit before/after callbacks on agent, model and tool calls, a built-in eval runner and a DB-backed session service; ADK 2.0 (May 2026) added a graph workflow runtime with HITL pauses. Gemini/Vertex-first; other providers go through LiteLLM. Durability is event-sourced sessions without automatic resume. Good Python fit if wrapped in a durable engine; TS port is younger.

### Cited Findings
- Versions: `google-adk` (Python) 2.15.1 (2026-11-25); 2.0.0 published 2026-05-19; 1.0.0 on 2025-05-20. `adk-go` v2.8.0 (2026-11-16); `adk-js` 2.5.0 (2026-11-12); `adk-java` active. Stars: Python 22.4k, Go 9.0k, Java 1.8k, JS 1.5k; Apache-2.0 — GitHub/PyPI API, 2026-11-28.
- Downloads last month: `google-adk` ~11.3M, `@google/adk` ~1.7M — pypistats, npm API.
- ADK 2.0 replaced the hierarchical executor with a graph-based workflow runtime (routing, fan-out/fan-in, loops, retries, HITL pauses); overrides of `_run_async_impl()` are silently bypassed, so custom logic moves to callbacks — [DEV Community, ADK 2.0 migration](https://dev.to/peytongreen_dev/google-adk-20-is-now-stable-workflow-runtimes-breaking-changes-and-how-to-migrate-4ah8) (secondary).
- Callbacks fire before and after agent, model and tool calls; non-Gemini models via LiteLLM; a 2.0 alpha pinned LiteLLM to 1.82.6, excluding 1.82.7–1.82.8 after a LiteLLM supply-chain compromise — [DEV Community](https://dev.to/peytongreen_dev/google-adk-20-is-now-stable-workflow-runtimes-breaking-changes-and-how-to-migrate-4ah8) (secondary).
- Built-in evaluation: test cases with input, expected tool trajectory and final response, run as a suite — [same source](https://dev.to/peytongreen_dev/google-adk-20-is-now-stable-workflow-runtimes-breaking-changes-and-how-to-migrate-4ah8); `adk eval` CLI and `AgentEvaluator` — [ADK evaluate docs](https://google.github.io/adk-docs/evaluate/) (training knowledge, not re-fetched).
- Callback names `before_model_callback`, `after_model_callback`, `before_tool_callback`, `after_tool_callback`; returning a value from a "before" callback short-circuits the call — [ADK callbacks docs](https://google.github.io/adk-docs/callbacks/) (training knowledge, not re-fetched).
- `DatabaseSessionService` persists sessions/events via SQLAlchemy (Postgres works) — [ADK sessions docs](https://google.github.io/adk-docs/sessions/session/) (training knowledge, not re-fetched).
- Diagrid (a Dapr vendor) classifies ADK as event-sourced sessions with no automatic failure detection, auto-resume or distributed execution — [Diagrid, 2026-03-02](https://www.diagrid.io/blog/still-not-durable-how-microsoft-agent-framework-and-strands-agents-repeat-the-same-mistake) (vendor opinion).
- Temporal lists Google ADK among its agent integrations — [Cadenya](https://cadenya.com/other-content/durable-execution-for-ai-agents).

### Inferences
- R1: strong. A `before_tool_callback` can call our tool gateway and return its result (short-circuit), and a `before_model_callback` can do the same for models, or a custom `BaseLlm` can call the gateway. The callback model is the closest of the big SDKs to "gateway as middleware".
- R5: ADK has YAML "Agent Config" for declarative agents (training knowledge; verify) — would align with our specs, but we would still own the spec format.
- R7: Anthropic/OpenAI via LiteLLM adds a dependency with a supply-chain incident on record; Anthropic also has a native Claude wrapper for Vertex (unverified for direct API).
- R3: ADK emits OTel spans; default docs steer to Google Cloud Trace, but OTLP to Jaeger/Phoenix should work (Arize documents ADK instrumentation; not verified this session).
- Release cadence is weekly and 2.0 had silent breaking changes: pin tightly.

### Gaps
- Whether ADK 2.0 workflow HITL pauses persist across process restarts in a DB session service: no primary source fetched.
- Parity of `adk-js` 2.5 with Python (evals, callbacks, LiteLLM equivalent): not verified.

## Microsoft Agent Framework (Python and .NET; Go separate)

### Takeaway
The GA (1.0, April 2026) successor of Semantic Kernel and AutoGen, MIT, with agent/function/chat middleware, typed graph workflows with per-superstep checkpointing and HITL requests stored in checkpoints, built-in OTel, and MCP tools. Checkpoints are manual-resume snapshots (no crash detection or leasing); the production durable path is Azure Durable Task. Red flag observed today: the GitHub repo URL returned 404.

### Cited Findings
- 1.0 for .NET and Python shipped in early April 2026 — [Visual Studio Magazine, 2026-04-06](https://visualstudiomagazine.com/articles/2026/04/06/microsoft-ships-production-ready-agent-framework-1-0-for-net-and-python.aspx); [Microsoft DevBlogs, 2026-04-03](https://devblogs.microsoft.com/agent-framework/microsoft-agent-framework-version-1-0/). Release candidate was 2026-02-19 — [DevBlogs](https://devblogs.microsoft.com/foundry/microsoft-agent-framework-reaches-release-candidate/). First announced 2025-10-01 — [DevBlogs](https://devblogs.microsoft.com/foundry/introducing-microsoft-agent-framework-the-open-source-engine-for-agentic-ai-apps/).
- PyPI `agent-framework` 1.26.0 (2026-11-12); `agent-framework-core` 1.0.0 uploaded 2026-04-02 — PyPI API, 2026-11-28. A "harness" and connectors went GA in August 2026 — [InfoQ, 2026-08](https://infoq.com/news/2026/08/agent-framework-harness-ga).
- `microsoft/autogen` is archived (61.9k stars); `microsoft/semantic-kernel` still releases (python-1.47.0 on 2026-11-05, dotnet-1.82.0 on 2026-11-07); `microsoft/agent-framework-go` is a separate repo at v0.3.1 (2026-11-13) — GitHub API, 2026-11-28.
- Unverified red flag: `https://github.com/microsoft/agent-framework` returned HTTP 404 on 2026-11-28 both via the GitHub API and a plain HTTPS request, although PyPI metadata still points there and no rename notice was found — own check; [search found no move notice](https://devblogs.microsoft.com/agent-framework/?p=5473). Could be transient, a rename, or visibility change; recheck before relying on it.
- Workflows save a `WorkflowCheckpoint` per superstep when checkpoint storage is configured; pending human requests are stored in checkpoints and re-issued on restore; samples include checkpoint+HITL resume and Cosmos DB checkpoint storage — [Ravi Chaganti blog](https://ravichaganti.com/blog/visualizing-and-checkpointing-workflows-in-microsoft-agent-framework/); [MS TechCommunity HITL post](https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/building-human-in-the-loop-ai-workflows-with-microsoft-agent-framework/4460342).
- Critique: work inside a failed superstep is lost and parallel executors re-run; resume is manual with a `checkpoint_id`; no locks/leases/fencing, so two processes can resume the same checkpoint; no built-in tool retry policy; real recovery requires the Azure Durable Task Extension/Scheduler — [Diagrid, 2026-03-02](https://www.diagrid.io/blog/still-not-durable-how-microsoft-agent-framework-and-strands-agents-repeat-the-same-mistake) (vendor opinion, pre-GA). A `microsoft/agent-framework-durable-extension` repo exists (updated 2026-11-24) — GitHub API.
- Migration guide from AutoGen exists — [Microsoft Learn](https://learn.microsoft.com/en-us/agent-framework/migration-guide/from-autogen/).
- Middleware types (agent run, function invocation, chat client) and built-in OTel GenAI-semconv tracing; chat clients for Azure OpenAI, OpenAI, Anthropic, Ollama and others — [Agent Framework docs](https://learn.microsoft.com/en-us/agent-framework/) (training knowledge, not re-fetched).

### Inferences
- R1: function-invocation middleware and chat-client middleware map well onto tool and model gateways.
- R2: checkpointing is close to what we need conceptually but lacks leasing and auto-resume off Azure; we would still build recovery or wrap in DBOS.
- Language: Python and .NET only, no TypeScript. Azure/Foundry gravity in docs and samples.
- The 404 plus heavy Azure orientation make it a weaker bet for a self-hosted, vendor-neutral platform than its feature list suggests.

### Gaps
- Cause of the GitHub 404; current star count and release cadence on GitHub could not be read.
- Whether non-Azure checkpoint stores include Postgres out of the box: not verified.

## Claude Agent SDK (Python and TypeScript)

### Takeaway
It is Claude Code as a library: it spawns and supervises a `claude` CLI subprocess per session that owns a shell, working directory and JSONL transcripts on local disk. Excellent hooks and permissions, but Claude-only, built around file/shell tools, about 1 GiB RAM per session, best-effort transcript mirroring, and governed by Anthropic Commercial Terms rather than an OSS license. Disqualified as the platform's generic loop (R1 model gateway, R2, R6, R7); relevant only as a candidate coding-agent backend.

### Cited Findings
- "A library that runs the Claude Code binary," with built-in tools to read, write and edit files, run commands and search the web; hooks, subagents, MCP, permissions, sessions; skills/commands/memory load from `.claude/` and `~/.claude/` — [Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview).
- License: governed by Anthropic's Commercial Terms of Service — [overview](https://code.claude.com/docs/en/agent-sdk/overview). GitHub reports no SPDX license for the TS repo; Python repo shows MIT — GitHub API.
- Versions: Python v0.2.189, TS v0.3.332 (both 2026-11-25), releases every few days; stars 8.7k (Py), 1.9k (TS); downloads last month ~40M (PyPI), ~82.8M (npm) — GitHub/PyPI/npm API, 2026-11-28.
- Hosting: "spawns and supervises a `claude` CLI subprocess that owns a shell, a working directory, and session files on disk"; one session = one subprocess; 1 GiB RAM, 5 GiB disk, 1 CPU per agent as a starting point; no top-level session timeout; memory grows over long sessions — [Hosting the Agent SDK](https://code.claude.com/docs/en/agent-sdk/hosting).
- Persistence: transcripts are local by default; a `SessionStore` adapter mirrors them, but mirror writes are best-effort: on failure the SDK drops the batch, emits `mirror_error` and continues — [Hosting](https://code.claude.com/docs/en/agent-sdk/hosting).
- Multi-tenant isolation needs `setting_sources=[]`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, per-tenant `CLAUDE_CONFIG_DIR` and `cwd`, and per-tenant egress rules — [Hosting](https://code.claude.com/docs/en/agent-sdk/hosting).
- Model routing: Anthropic API, Bedrock or Google Cloud's Agent Platform; `ANTHROPIC_BASE_URL` can route model calls through a proxy that injects the key — [Hosting](https://code.claude.com/docs/en/agent-sdk/hosting).
- OTel: inherits OTEL env vars; traces need `CLAUDE_CODE_ENHANCED_TELEMETRY_BETA=1`; prompts and tool inputs are excluded by default — [Hosting](https://code.claude.com/docs/en/agent-sdk/hosting).

### Inferences
- R1: tool calls are interceptable (PreToolUse hooks, `canUseTool`, in-process MCP), but model calls leave the subprocess directly; the only model-gateway hook is an HTTP proxy via `ANTHROPIC_BASE_URL`, which our gateway could be, but then the gateway sees Anthropic wire format only.
- R2: not met; the loop state lives in the subprocess and best-effort JSONL. R6: shell/file tools exist by default and must be disabled and audited. R7: Claude only. Multi-tenancy costs a process per session.
- Fit: candidate for the D16 coding-agent backend (a separate, sandboxed component), not the platform's loop.

### Gaps
- Exact option names to remove all built-in tools (allowed/disallowed tools) were not re-read this session.

## Mastra (TypeScript)

### Takeaway
The most complete TS-native agent framework: 1.0 since January 2026, very active (minor releases weekly), Postgres storage, workflows with suspend/resume snapshots, agent HITL, input/output processors, scorers for evals, an OTel exporter (and Arize/Langfuse), MCP client and server, and a new `DurableAgent`. Apache-2.0 except `ee/` folders. The agent loop is Mastra's (built on Vercel AI SDK), so per-call interception relies on processors/tool wrappers; workflow durability is snapshot-based.

### Cited Findings
- `@mastra/core` 1.86.0 (2026-11-25); 1.0.0 published 2026-01-20; 29.9k stars; ~14.7M npm downloads last month; `@mastra/pg` 1.38.0, `@mastra/mcp` 2.11.0, `@mastra/otel-exporter` 1.6.2, `@mastra/arize` 1.4.2, `@mastra/evals` 1.10.12 — GitHub/npm API, 2026-11-28.
- License: content under any `ee/` directory (e.g. `@mastra/core/auth/ee`, `@mastra/core/agent-builder/ee`, `@mastra/editor/ee`) is under a separate `ee/LICENSE`; everything else Apache-2.0 — [Mastra LICENSE.md](https://raw.githubusercontent.com/mastra-ai/mastra/main/LICENSE.md).
- Workflows: `suspend()` inside a step sets status `suspended`; the execution state is saved as a snapshot in the configured storage provider and "persist[s] across deployments and application restarts"; `run.resume()` with `resumeData` validated by `resumeSchema`; `createRun({ runId })` to resume by ID; `sleep()`/`sleepUntil()`. The page does not describe what happens on a crash mid-step — [Suspend and resume docs](https://mastra.ai/docs/workflows/suspend-and-resume).
- Docs index lists: PostgreSQL storage and PG vector store, OTel/Arize/Langfuse exporters, scorers (`createScorer`, `MastraScorer`, built-in scorers), `MCPClient` and `MCPServer`, agent and workflow human-in-the-loop, agent input/output processors, `DurableAgent` ("Durable agent execution"), and a migration from `.network()` to supervisor agents — [mastra.ai/llms.txt](https://mastra.ai/llms.txt).
- Models are `provider/model` strings (e.g. `anthropic/...`, `openai/...`, `google/...`) — [Mastra docs](https://mastra.ai/docs). Temporal lists Mastra among its integrations — [Cadenya](https://cadenya.com/other-content/durable-execution-for-ai-agents).

### Inferences
- R1: tool-gateway enforcement is easy (we define tools, or point `MCPClient` at our gateway); a model gateway works by a custom AI SDK provider/base URL. Per-step journal semantics inside `agent.generate()` depend on `DurableAgent`, which I could not read in detail.
- R2: snapshot-per-suspend is fine for approval waits; replay-not-rerun of each model/tool step is not documented. Pair with DBOS-TS or use workflows where each step is one model or tool call.
- R5: Mastra encourages code-defined agents; a generic YAML-driven loop means using Mastra as a library and ignoring much of it (Studio, agent-builder `ee`).
- Red flags: very fast churn (86 minors in ~10 months), API migrations (`AgentNetwork` → `.network()` → supervisor), `ee/` license carve-outs.

### Gaps
- `DurableAgent` semantics (what is journaled, which backend) and whether the scripted-fake-model testing story is first-class: not fetched.

## Vercel AI SDK (TypeScript; v6 and v7)

### Takeaway
The de facto TS model-abstraction layer (~196M npm downloads/month), Apache-2.0, provider-neutral, with `ToolLoopAgent`, tool approval, a stable MCP client, OTel telemetry and mock models for tests. Best used as building blocks (`generateText`/`streamText` per step) inside our own loop. Its durable path, `WorkflowAgent` on the Workflow DevKit, can self-host on a Postgres "World", but is Vercel-led and young.

### Cited Findings
- `ai` 6.0.0 published 2025-12-22; 7.0.0 published 2026-06-25; latest 7.0.184 with 6.x still maintained (6.0.339); `@ai-sdk/workflow` 2.0.116; `workflow` 5.8.0; `@workflow/world-postgres` 5.5.0 — npm registry, 2026-11-28. Apache-2.0 — [vercel/ai LICENSE](https://github.com/vercel/ai). 28.3k stars — GitHub API.
- AI SDK 6: `ToolLoopAgent` (default `stopWhen: stepCountIs(20)`), `Agent` is an interface; `needsApproval: true` or a predicate; stable MCP client in `@ai-sdk/mcp` with HTTP transport and OAuth; DevTools middleware — [AI SDK 6 blog, 2025-12-22](https://vercel.com/blog/ai-sdk-6).
- AI SDK 7: `needsApproval` is specific to `WorkflowAgent`; `generateText`, `streamText` and `ToolLoopAgent` use `toolApproval` — [Cadenya on AI SDK 7](https://cadenya.com/other-content/durable-agents-vercel-ai-sdk) (secondary). `WorkflowAgent` replaces `DurableAgent`, requires Workflow 5.1+; a tool whose `execute` is marked `'use step'` runs as a durable step and `needsApproval` suspends until a user responds hours or days later; approvals are recorded as workflow events — [Vercel KB: agent approval workflows](https://vercel.com/kb/guide/agent-approval-workflow-stack-guide), [What is WorkflowAgent](https://vercel.com/kb/guide/what-is-workflowagent).
- Vercel Workflow self-hosting outside Vercel uses a "Postgres World"; Apache-2.0; runs pinned to the deployment that started them; docs warn a hook token does not authorize the caller — [Cadenya](https://cadenya.com/other-content/durable-execution-for-ai-agents).
- Temporal lists Vercel AI SDK as an integration — [Cadenya](https://cadenya.com/other-content/durable-execution-for-ai-agents).
- OTel via `experimental_telemetry` on each call; `MockLanguageModelV2`/`simulateReadableStream` in `ai/test` for scripted tests — [AI SDK telemetry docs](https://ai-sdk.dev/docs/ai-sdk-core/telemetry), [AI SDK testing docs](https://ai-sdk.dev/docs/ai-sdk-core/testing) (training knowledge, not re-fetched; mock class version suffix may have changed in v7).

### Inferences
- R1: best-in-class for "own the loop in TS": call `generateText` with `stopWhen: stepCountIs(1)` (or no `execute` on tools) so each model step returns tool calls to our code, which routes them through the tool gateway and journals them. Model gateway = a custom provider or base URL.
- R2: either DBOS-TS around each step, or WorkflowAgent + Postgres World. The latter is newer and Vercel-centric; DBOS on our Postgres is simpler to reason about.
- R4/R7: strong. Major-version cadence (v5 mid-2025, v6 Dec 2025, v7 Jun 2026) means a migration roughly every 6 months.

### Gaps
- Maturity and operational story of `@workflow/world-postgres` outside Vercel (no independent production reports found).

## Other frameworks (brief)

### Takeaway
None of these beats the options above for this project. Agno and CrewAI hide the loop behind high-level abstractions; smolagents' flagship agent executes code; Strands is AWS-centric with weak durability and a mid-2026 repo restructure; LlamaIndex workflows and BeeAI are viable but niche; Letta is a stateful agent server; DSPy is a prompt-optimisation library, not a runtime; Inngest AgentKit looks stale.

### Cited Findings
- **Agno** (Python): v3.2.1 (2026-11-17), 43.3k stars, Apache-2.0, ~2.5M PyPI downloads/month — GitHub/pypistats API. Includes AgentOS runtime, Postgres storage, tool hooks and HITL confirmations (training knowledge, not re-fetched). A practitioner field guide compares its durability with OpenAI Agents SDK and Pydantic AI — [abhishek.it](https://abhishek.it/blog/agent-frameworks-durability-2026) (not opened).
- **CrewAI** (Python): 1.15.45 (2026-11-24), 61.3k stars, MIT, ~2.5M downloads/month — GitHub/pypistats. Durability: task replay plus `@persist`, no automatic failure detection or resume — [Diagrid](https://www.diagrid.io/blog/still-not-durable-how-microsoft-agent-framework-and-strands-agents-repeat-the-same-mistake). Role/crew abstraction runs the loop internally (disqualifier for R1).
- **smolagents** (Hugging Face, Python): v1.26.0 (2026-05-29), no release in 6 months, 30.6k stars, Apache-2.0 — GitHub API. Its main `CodeAgent` writes and executes Python (conflicts with D14/R6); `ToolCallingAgent` exists (training knowledge).
- **Strands Agents** (AWS): `strands-agents/sdk-python` now redirects to `strands-agents/harness-sdk`, a Python+TS monorepo (python/v1.68.0 and typescript/v1.27.0 on 2026-11-27); old `sdk-typescript`, `tools`, `docs` repos archived; 9.3k stars; `strands-agents` ~38.5M PyPI and `@strands-agents/sdk` ~3.2M npm downloads/month — GitHub/pypistats/npm API. Rename coverage is secondary and inconsistent (June vs September 2026) — [SiliconANGLE, 2026-09-21](https://siliconangle.com/2026/09/21/aws-debuts-strands-harness-an-open-source-ai-agent-that-can-be-deployed-in-any-environment/), [Xenospectrum](https://xenospectrum.com/en/strands-harness-sdk-agentcore-boundary/). Durability critique: sessions persist messages not execution state; restart re-runs the event loop; failed graphs restart from the beginning; only 429s retried; long workflows can't pause/resume (issue #1138) — [Diagrid](https://www.diagrid.io/blog/still-not-durable-how-microsoft-agent-framework-and-strands-agents-repeat-the-same-mistake).
- **LlamaIndex agent workflows**: `llama_index` v0.14.26 (2026-11-13), 53k stars, MIT; workflows split into `run-llama/workflows-py` (`llama-agents` 0.12.9, 2026-11-17) — GitHub API. Event-driven steps with context serialization (training knowledge). RAG-centric heritage.
- **BeeAI Framework** (IBM / Linux Foundation): python_v0.1.86 and typescript_v0.1.32 (2026-11-02), 3.5k stars, Apache-2.0 — GitHub API. Pre-1.0, small community; Python and TS parity is a plus.
- **Letta** (ex-MemGPT): 0.16.8 (2026-05-14), last push 2026-10-18, 25.6k stars, Apache-2.0 — GitHub API. A stateful agent server with its own memory model and API; the server owns the loop (R1 disqualifier); release cadence slowed.
- **DSPy**: 3.5.0 (2026-11-10), 39.3k stars, MIT — GitHub API. Program/prompt optimisation; not a durable runtime. Possibly useful later for optimising prompts offline.
- **VoltAgent** (TS): `@voltagent/core` 2.11.1 (2026-11-04), 11k stars, MIT, ~190k npm downloads/month — GitHub/npm API. Smaller Mastra alternative.
- **Inngest AgentKit** (TS): last release 0.13.2 on 2025-11-13, last push 2026-04-29 — GitHub API; looks unmaintained. Inngest server is SSPL — [Cadenya](https://cadenya.com/other-content/durable-execution-for-ai-agents).

### Inferences
- Only Agno (Python) and LlamaIndex workflows are worth a second look among these, and both still hide more of the loop than we want.
- Strands' huge download numbers are likely driven by AWS tooling (AgentCore) dependencies rather than direct adoption (inference).

### Gaps
- Agno's exact per-tool hook API and Postgres durability semantics were not fetched.

## Durable-execution engines that wrap any loop

### Takeaway
DBOS Transact is the best fit for R2+R8: an MIT library (Python, TS, Go, Java) that checkpoints workflow steps into our own Postgres, replays completed step outputs after a crash, supports multi-day durable waits, and already integrates with OpenAI Agents SDK and Pydantic AI. It gives most of the journal semantics, not all: steps are at-least-once, so tool calls still need our idempotency keys, and the journal schema is DBOS's, not our domain journal. Temporal is the heavyweight alternative; Restate (BSL) and Inngest (SSPL) have license issues; Hatchet (MIT, Postgres-based) is a credible middle option.

### Cited Findings
- **DBOS**: `dbos-transact-py` 3.7.0 and `dbos-transact-ts` v5.7 (both 2026-11-24), weekly releases, MIT, 1.7k/1.5k stars; ~5.0M PyPI and ~3.7M npm downloads/month — GitHub/pypistats/npm API. A library plus Postgres; Conductor management console is proprietary (Pro $99/mo, Teams $499/mo); `recv`, events and durable sleep, and with `suspend=True` a waiting workflow uses no resources; versions by code hash or `DBOS.patch()`; integrates with OpenAI Agents SDK and Pydantic AI — [Cadenya, 2026-10-08, checked 2026-11-20](https://cadenya.com/other-content/durable-execution-for-ai-agents) (written by a competing vendor).
- DBOS checkpoints each LLM call and tool execution so a crashed agent resumes from its last completed step — [DBOS compare page](https://www.dbos.dev/compare); "a Postgres-backed library rather than a separate orchestration service" — [Why DBOS](https://docs.dbos.dev/why-dbos). Pydantic AI runs `agent.run()` inside a DBOS workflow, Postgres recommended for production — [Pydantic AI DBOS docs](https://pydantic.dev/docs/ai/capabilities/durable_execution/dbos/). OpenAI Agents SDK integration supports SQLite or Postgres and HITL — [DBOS March 2026 blog](https://www.dbos.dev/blog/dbos-new-features-march-2026).
- DBOS steps are retried/re-executed if a crash happens during the step (at-least-once); completed steps' outputs are read back from the database on recovery; workflow IDs act as idempotency keys — [DBOS step tutorial](https://docs.dbos.dev/python/tutorials/step-tutorial) (training knowledge, not re-fetched).
- **Temporal**: MIT; self-hosting is four services plus a DB (Postgres, MySQL or Cassandra); SDKs in 8 languages; integrations with OpenAI Agents SDK, Vercel AI SDK, Google ADK, LangGraph, Mastra, Pydantic AI, Strands; `temporalio` 1.37.0 (2026-11-24) — [Cadenya](https://cadenya.com/other-content/durable-execution-for-ai-agents); TS SDK v1.27.0 (2026-11-25) — GitHub API.
- **Restate**: single binary with its own storage (no Postgres); Business Source License 1.1 (verified in repo LICENSE); integrations with Pydantic AI and OpenAI Agents SDK — [Cadenya](https://cadenya.com/other-content/durable-execution-for-ai-agents); restate v1.8.1 hotfixes in Nov 2026 — GitHub API.
- **Inngest**: one binary, SQLite default, Postgres to scale; server SSPL, SDKs Apache-2.0; agents often use 10+ executions per run — [Cadenya](https://cadenya.com/other-content/durable-execution-for-ai-agents).
- **Hatchet**: MIT, 8.4k stars, very active (v0.120.24 on 2026-11-23; Python SDK 2.0 in alpha) — GitHub API. Postgres-backed task queue/durable workflows (training knowledge).
- **Dapr Agents / Diagrid** also positions itself here; the OpenAI Agents SDK lists Dapr as a durable integration — [Running agents docs](https://openai.github.io/openai-agents-python/running_agents/).

### Inferences
- DBOS on our Postgres 16 meets R2 and R8 with the least infrastructure: one model call = one step, one tool-gateway call = one step (idempotency key = workflow ID + step ID), approval = `recv` on a topic with multi-day wait. It does not give us an append-only domain journal for audit; we would either read DBOS's tables or also write our own journal rows inside the steps.
- Using DBOS also makes the agent framework choice less important: whatever loop we write, durability comes from DBOS, so a thin custom loop is viable.
- Temporal adds 4 services to Docker Compose and its determinism rules; justified only at a scale we don't have.
- Watch-out: DBOS's code-hash versioning means long-waiting runs pinned to old code need a recovery plan on deploy (patching or version-aware recovery).

### Gaps
- No independent production reports of DBOS with multi-day agent approvals; only vendor material.
- Whether DBOS's per-step overhead is acceptable for streaming token output (likely stream outside the step and checkpoint the final message; unverified).

## The "no framework" option

### Takeaway
Owning the loop (provider SDKs or a thin abstraction like Vercel AI SDK core / LiteLLM / any-llm, plus the official MCP SDK, wrapped in DBOS) is the best match for R1, R2 and R5, and is endorsed by well-known practitioner guidance. A minimal loop is a few hundred lines; the real effort is the gateways, journal and evals, which we must build in any case.

### Cited Findings
- Anthropic recommends developers "start by using LLM APIs directly", noting frameworks add abstraction layers that can obscure prompts and responses and make debugging harder — [Anthropic, Building effective agents, 2024-12-19](https://www.anthropic.com/engineering/building-effective-agents) (training knowledge, not re-fetched).
- 12-Factor Agents (27.5k stars, last push 2025-09-21) argues for owning prompts, context window and control flow, unifying execution and business state, and launch/pause/resume via simple APIs — [humanlayer/12-factor-agents](https://github.com/humanlayer/12-factor-agents) (stars via GitHub API; factor list from training knowledge).
- Official MCP SDKs: Python v2.3.0 (2026-10-02, 25k stars, MIT) and TypeScript v2.4.0 (2026-10-23, 13.8k stars; a 1.x line still patched, 1.32.2) — GitHub API.
- Provider abstraction libraries: LiteLLM v1.108.20 (2026-11-27, 64k stars) had a supply-chain compromise in 1.82.7–1.82.8 — [DEV Community](https://dev.to/peytongreen_dev/google-adk-20-is-now-stable-workflow-runtimes-breaking-changes-and-how-to-migrate-4ah8); mozilla-ai `any-llm` 1.55.0 (2026-11-25, 2.3k stars, Apache-2.0) — GitHub API.
- Anthropic's client SDK offers a beta tool runner, but its docs position the client SDK as "you write the tool loop yourself" — [Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview).

### Inferences
- Effort estimate (inference, not sourced): generic loop over a normalised message/tool-call schema ~300–600 lines; two provider adapters (Anthropic, OpenAI) ~300 lines each or zero with Vercel AI SDK / any-llm; MCP client integration small with official SDKs; OTel GenAI-semconv spans ~100–200 lines; scripted fake model for tests ~100 lines. Roughly 1–2 engineer-weeks for a solid core, versus a similar time to learn, bend and pin a framework, and with no framework-upgrade treadmill.
- What we lose: ready-made handoffs/multi-agent patterns, studio UIs, built-in eval runners and memory. Most are things we either don't want (hidden control flow) or must customise anyway (evals against our seed).
- Risk: provider-specific features (prompt caching, reasoning blocks, server tools) need per-provider code; a thin abstraction (AI SDK in TS, any-llm or direct SDKs in Python) contains this.

### Gaps
- No quantitative study comparing build/maintenance cost of custom loops vs frameworks; evidence is practitioner opinion.

## Shortlist for this project

### Takeaway
Python: (1) custom loop on provider SDKs/any-llm + MCP SDK + DBOS; (2) OpenAI Agents SDK + DBOS; (3) Google ADK + DBOS. TypeScript: (1) custom loop on Vercel AI SDK core + MCP SDK + DBOS-TS; (2) Mastra (with Postgres storage, tool calls through our gateway); (3) OpenAI Agents SDK JS + DBOS-TS, or Vercel `WorkflowAgent` + Postgres World if one engine for both loop and durability is wanted.

### Cited Findings
- DBOS is MIT, Postgres-only, and available for both languages with integrations for OpenAI Agents SDK and Pydantic AI — [Cadenya](https://cadenya.com/other-content/durable-execution-for-ai-agents), [DBOS](https://www.dbos.dev/compare).
- OpenAI Agents SDK exposes `call_model_input_filter`, tool guardrails, `needs_approval` and `RunState` serialization, and lists DBOS/Temporal/Restate/Dapr — [Running agents](https://openai.github.io/openai-agents-python/running_agents/), [HITL](https://openai.github.io/openai-agents-python/human_in_the_loop/).
- Vercel AI SDK 6/7 provides provider-neutral `generateText`/`streamText`, tool approval and a stable MCP client — [AI SDK 6 blog](https://vercel.com/blog/ai-sdk-6).
- Mastra has Postgres storage, OTel/Arize exporters, scorers, MCP and HITL — [mastra.ai/llms.txt](https://mastra.ai/llms.txt).
- Claude Agent SDK's subprocess-per-session, local-disk state and Claude-only models — [Hosting](https://code.claude.com/docs/en/agent-sdk/hosting).

### Inferences
- **Python**
  1. **Custom loop + DBOS** (provider SDKs or any-llm, official MCP Python SDK, OTel SDK with OpenInference/GenAI conventions). Meets R1/R2/R5 by construction; smallest dependency surface; the journal and gateways are ours. Compare directly with Pydantic AI (covered separately), which is the main "thin framework" rival.
  2. **OpenAI Agents SDK + DBOS**. Biggest community, MIT, good hooks and approval model, official DBOS/Temporal paths. Cons: pre-1.0 churn (1.0 alpha), OpenAI-first features, must swap default tracing.
  3. **Google ADK + DBOS**. Best callback model (before/after model and tool with short-circuit), built-in evals, multi-language. Cons: Gemini-first, LiteLLM dependency for Anthropic/OpenAI, frequent breaking changes.
  - Not shortlisted: Microsoft Agent Framework (Azure gravity, no TS, repo 404 today), Agno/CrewAI (hidden loop), Claude Agent SDK (fails R1/R2/R6/R7 for the loop; keep for the coding-agent backend).
- **TypeScript**
  1. **Custom loop on Vercel AI SDK core + DBOS-TS** (official MCP TS SDK, AI SDK telemetry or manual OTel, `ai/test` mock models). Provider neutrality and tests come free; we own every step.
  2. **Mastra**. Most batteries for TS (Postgres, evals, OTel, MCP, HITL, Studio) on top of AI SDK. Cons: churn, `ee/` carve-outs, code-first agents vs our YAML specs, durability semantics of `DurableAgent` unverified.
  3. **OpenAI Agents SDK (JS) + DBOS-TS**, or **AI SDK `WorkflowAgent` + Workflow Postgres World**. The former mirrors the Python option but lags it; the latter gives durable steps and multi-day approvals natively but is new and Vercel-led.
- Cross-language note: Python has more mature durable-agent integrations (DBOS, Temporal, Restate all integrate with OpenAI Agents SDK and Pydantic AI); TS has the stronger provider abstraction (Vercel AI SDK). If we own the loop, either language works; DBOS is the common denominator.

### Gaps
- No head-to-head benchmark of these stacks on a multi-day HITL run with crash injection was found; a short spike (crash between model call and tool call, approval after restart) would settle R2 empirically.
