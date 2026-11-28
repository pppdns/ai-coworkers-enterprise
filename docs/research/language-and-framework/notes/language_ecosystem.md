# Python vs TypeScript: language ecosystem for the Foo agent platform (state as of 2026-11-28)

Scope note: about 22 searches and fetches. Primary sources are the MCP blog, the GitHub release pages of both MCP SDKs, the TypeScript devblog, Octoverse, and vendor docs (Pydantic, Vercel). Many other hits were secondary blogs; they're marked where used. Items marked "(prior knowledge, not re-verified)" come from the researcher's training data (cutoff mid-2026) and were not confirmed by a 2026 source in this session.

## 1. Official MCP SDKs: maturity, parity, which gets features first

### Takeaway
Both are Tier 1 official SDKs and both shipped v2 for the 2026-07-28 spec. TypeScript gets new protocol features first: in early 2026 Python went 2+ months without a release and got elicitation later than TypeScript. As of Oct 2026 TypeScript shipped the Skills extension, while Python's v2 still listed the tasks extension and DPoP as not implemented. For this project's needs (servers and clients, Streamable HTTP, OAuth, structured output) both are adequate; FastMCP 3.x (Python) is the most ergonomic server framework in either language.

### Cited Findings
- All four Tier 1 SDKs (Python, TypeScript, Go, C#) published betas on 2026-06-29 for the 2026-07-28 spec RC. Python `mcp 2.0.0b1`; TypeScript v2 beta as split packages `@modelcontextprotocol/server` and `@modelcontextprotocol/client` — [MCP blog, SDK betas](https://blog.modelcontextprotocol.io/posts/sdk-betas-2026-07-28/)
- Python v2: `FastMCP` class renamed `MCPServer`, decorator API carries over; the server answers both `server/discover` and the legacy `initialize` handshake; v1.x gets critical/security fixes only — [MCP blog](https://blog.modelcontextprotocol.io/posts/sdk-betas-2026-07-28/); [python-sdk releases](https://github.com/modelcontextprotocol/python-sdk/releases)
- TypeScript v2: ESM-only, Node.js 20+, Bun, Deno; accepts Standard Schema libraries such as Zod v4; codemod provided; `createMcpHandler` with adapters for Node, Express, Hono, Fastify; v1.x supported at least 6 months after v2 — [MCP blog](https://blog.modelcontextprotocol.io/posts/sdk-betas-2026-07-28/)
- Python SDK release history (2026): v2.0.0 stable Jul 28 (`pip install mcp` now installs 2.x); v2.1.0 Aug 24; v2.2.0 Sep 7 (idle Streamable HTTP sessions expire after 30 min, the OAuth client checks the issuer, redirects only within the same origin); v2.3.0 Oct 2 (latest). v2.0.0/2.2.0 notes say the **tasks extension (SEP-2663) and DPoP (SEP-1932) are not implemented yet** — [python-sdk releases](https://github.com/modelcontextprotocol/python-sdk/releases)
- TypeScript SDK: v2.4.0 on Oct 23 (packages `client`, `server`, `core`, `server-legacy`, `codemod`, `node`, plus `express`/`hono`/`fastify` adapters); adds **Skills over MCP (SEP-2640)**, `SkillsClient`, opt-in refresh `scope` for OAuth (e.g. Entra ID), and `ServerEvent` params so gateways can forward change notifications; 1.32.2 is the v1 backport line — [typescript-sdk releases](https://github.com/modelcontextprotocol/typescript-sdk/releases)
- Early-2026 lag: a secondary post says Python sat at v1.26.0 for 68 days while TypeScript shipped several releases; elicitation "lands for the first time" in Python after TypeScript shipped it; the Q1 2026 target for Python v2 passed without an alpha; MCP Apps were not announced for Python while TypeScript had them. The posts disagree on dates — [DEV, MCP Dev Summit 2026 for Python devs](https://dev.to/peytongreen_dev/mcp-dev-summit-2026-what-actually-changed-for-python-developers-16ep); [DEV, 5 MCP Dev Summit takeaways](https://dev.to/klement_gunndu/5-mcp-dev-summit-takeaways-that-change-how-you-build-python-agents-1olk) (secondary, conflicting dates)
- A third-party guide says new protocol features land first in TypeScript and Python, and Go follows — [Stainless MCP SDK comparison](https://www.stainless.com/mcp/mcp-sdk-comparison-python-vs-typescript-vs-go-implementations/) (secondary)
- FastMCP 3.0.0 ("Three at Last") went GA on 2026-02-18 after 2 betas and 2 RCs, with 100k+ pre-release installs. It's rebuilt around components, providers and transforms, and adds a CLI, component versioning and authorization. The repo moved from jlowin/fastmcp to PrefectHQ/fastmcp (same PyPI name and imports). Later releases: v3.2.0 (2026-03-30), v3.3.0 (2026-05-15) — [FastMCP updates](https://gofastmcp.com/v3/updates); [newreleases.io](https://newreleases.io/project/pypi/fastmcp/release/3.0.0)
- The Vercel AI SDK has stable `@ai-sdk/mcp` with `toolSearch()` for deferred MCP tools, and an experimental React `MCPAppRenderer` — [Vercel KB](https://vercel.com/kb/guide/vercel-ai-sdk-vs-tanstack-ai)

### Inferences
- The project builds 4 MCP servers and an MCP client inside the tool gateway. Both SDKs cover servers, clients, Streamable HTTP, OAuth and structured output. TypeScript's `ServerEvent` forwarding "for gateways" is a small plus for the tool gateway.
- The features Python lacks (tasks, DPoP, Skills over MCP) aren't on this project's critical path. Long human-approval waits belong in the platform's own journal, not in MCP tasks.
- Python's v2 rename (FastMCP→MCPServer) and the independent FastMCP 3.x create a naming split: two "FastMCPs". Pick one (official `mcp` v2 `MCPServer`, or PrefectHQ FastMCP 3.x) and pin it.

### Gaps
- No feature-by-feature parity matrix from the MCP project. Download figures ("both passed 1B downloads") appear only second-hand and weren't verified.
- Whether FastMCP 3.x has moved onto `mcp` v2 internals wasn't checked.

## 2. LLM provider SDKs and provider-neutral layers

### Takeaway
Anthropic and OpenAI ship official SDKs in both languages (prior knowledge). The provider-neutral layers differ: TypeScript has the Vercel AI SDK 7 (stable June 2026, ~38 first-party providers, OTel built in). Python has Pydantic AI's model abstraction and LiteLLM. LiteLLM had two supply-chain compromises on PyPI in 2026, so it's a poor default for a security-sensitive gateway.

### Cited Findings
- AI SDK 7.x stable 2026-06-25. Breaking: Node.js 22 and ESM-only; codemod `npx @ai-sdk/codemod v7`. ~38 first-party provider packages plus 100+ models via AI Gateway (same page also says 300+, inconsistent). Agent types `ToolLoopAgent`, `WorkflowAgent` (durable on Vercel Workflows, survives restarts and delayed approvals), `HarnessAgent`. `@ai-sdk/otel` follows "current GenAI semantic conventions" — [Vercel KB](https://vercel.com/kb/guide/vercel-ai-sdk-vs-tanstack-ai)
- Pydantic AI vs Vercel AI SDK (Pydantic's own page, checked 2026-09-24): both "Many" providers. Pydantic adds typed `Agent` with Pydantic validation, Pydantic Evals and Logfire/OTel. Vercel has no built-in evals. Pydantic AI can back a Vercel AI frontend via `VercelAIAdapter` — [Pydantic docs](https://pydantic.dev/docs/ai/comparisons/vs-vercel-ai-sdk/) (vendor framing)
- LiteLLM PyPI compromise #1: versions 1.82.7 and 1.82.8, 2026-03-24, TeamPCP campaign. A poisoned Trivy GitHub Action leaked the PyPI token; the malware stole credentials, and 1.82.8 shipped a malicious `.pth` file — [BleepingComputer](https://bleepingcomputer.com/news/security/popular-litellm-pypi-package-compromised-in-teampcp-supply-chain-attack); [InfoQ](https://infoq.com/news/2026/03/litellm-supply-chain-attack/); [JFrog](https://research.jfrog.com/post/litellm-compromised-teampcp/)
- LiteLLM compromise #2: v1.107.0 pushed to PyPI and Docker on 2026-10-21 via a compromised release pipeline; users told to rotate credentials. Socket estimates ~23M weekly downloads — [Help Net Security](https://www.helpnetsecurity.com/2026/10/22/litellm-compromised-supply-chain-attack-pypi-docker/)

### Inferences
- For a model gateway that must hold provider keys and never leak secrets (D13), a thin in-house adapter over the official Anthropic and OpenAI SDKs is defensible in either language. If a library is used, Pydantic AI's model layer (Python) or AI SDK core (TS) beats LiteLLM on supply-chain risk.
- Supply-chain risk isn't Python-only: npm had worm-style compromises in 2025 (prior knowledge, not re-verified: "Shai-Hulud"). The defense is the same in both: lockfiles, hashes, pinned versions, no install-time scripts.

### Gaps
- any-llm (Mozilla.ai) and Google's GenAI SDKs weren't covered by results. Anthropic/OpenAI SDK version numbers weren't verified in this session.

## 3. Agent frameworks by language and parity of dual-language ones

### Takeaway
Python has the deeper agent-framework bench (Pydantic AI with native DBOS/Temporal/Restate/Prefect durability, plus LangGraph, OpenAI Agents SDK, ADK, MS Agent Framework, smolagents, Agno). TypeScript has Vercel AI SDK 7 and Mastra 1.x, both strong, plus JS ports of LangGraph, OpenAI Agents and ADK. Python ports generally lead their JS twins by version number. The Claude Agent SDK is near-parity in both, with Python slightly behind on bundled CLI version.

### Cited Findings
- Pydantic AI supports multiple durable-execution backends: docs pages list Temporal, DBOS, Prefect and Restate as officially supported; another lists 8 (adding AWS Lambda, Absurd, pgtask, Airflow) plus a builder. `DBOSAgent` wrapper is "to be removed in v3"; new code should use the `DBOSDurability` capability — [Pydantic durable execution](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/); [DBOS integration](https://pydantic.dev/docs/ai/integrations/durable_execution/dbos/); [Temporal blog, Nov 2025](https://temporal.io/blog/build-durable-ai-agents-pydantic-ai-and-temporal)
- Pydantic's comparison page credits Pydantic AI with "durable execution through nine integrations" — [Pydantic docs](https://pydantic.dev/docs/ai/comparisons/vs-vercel-ai-sdk/)
- Mastra 1.0 stable 2026-01-21, with AI SDK v6 support, ~300k weekly npm downloads and 19.4k stars at launch (maintainer-reported). It builds on the Vercel AI SDK. License reported as Apache-2.0 by one source and Elastic-2.0 by another (conflicting) — [Mastra blog](https://mastra.ai/blog/announcing-mastra-1); [Mastra changelog](https://mastra.ai/blog/changelog-2026-01-20)
- OpenAI Agents SDK: April 2026 report lists TS going 0.3.2→0.8.3 vs Python 0.6.1→0.14.x — Python ahead by version — [AgentGuides April 2026](https://codehalwell.github.io/AgentGuides/updates/april-2026-summary/) (secondary)
- Google ADK for TypeScript announced (Dec 2025 per one guide) — [Google Developers Blog](https://developers.googleblog.com/introducing-agent-development-kit-for-typescript-build-ai-agents-with-the-power-of-a-code-first-approach/)
- Claude Agent SDK: official docs say Python and TypeScript expose the same tools, agent loop and context management. TS versions track the bundled CLI (SDK v0.3.191 ↔ Claude Code v2.1.191) — [Claude Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview.md); [TS reference](https://code.claude.com/docs/en/agent-sdk/typescript.md). Secondary sources report TS 0.3.314 / Python 0.2.175 on 2026-10-30, with Python bundling a slightly older CLI — [developersdigest](https://www.developersdigest.tech/blog/claude-agent-sdk-whats-new-2026) (unverified)
- A widely repeated claim that Python frameworks are "6–12 months ahead" of Node equivalents comes from an AI-generated answer page and isn't trustworthy — [checkthat.ai](https://checkthat.ai/ai-answers/92742a50-4d3f-4f75-aa63-bb11fac5deb3)

### Inferences
- The Claude Agent SDK runs the Claude Code CLI, with its own tools and code execution. That conflicts with D14 (no code execution) and with the provider-neutral gateway, so it's not a candidate for the platform's agent loop in either language.
- The project needs its own journal, policy gateway and approval waits, so it'll own the loop. A framework adds value mainly as the model abstraction plus tool-call plumbing. Pydantic AI (Python) and AI SDK core (TS) are the closest fits. Their durable integrations (DBOS, Vercel Workflows) partly overlap with the custom journal design (M14).
- Microsoft Agent Framework is Python and .NET, not TypeScript (prior knowledge, not re-verified). smolagents and Agno are Python-only.

### Gaps
- No verified current parity data for LangGraph.js vs LangGraph Python, or OpenAI Agents JS vs Python, beyond version numbers.

## 4. Evals and observability

### Takeaway
Python leads on evals (pydantic-evals, Inspect, DeepEval). TypeScript has promptfoo (now owned by OpenAI) and Braintrust/AI SDK telemetry. OTel GenAI conventions are still experimental in both languages. OTel's own GenAI instrumentation lives in Python contrib. OpenInference (Phoenix) covers both Python and JS.

### Cited Findings
- OTel GenAI semantic conventions remain experimental with no public stabilization timeline (May 2026). In June 2026 the GenAI, provider-specific and MCP conventions moved to a dedicated repo, which had no official release as of 2026-08-21 — [Greptime, May 2026](https://greptime.com/blogs/2026-05-09-opentelemetry-genai-semantic-conventions); [DEV, "not stable yet"](https://dev.to/azena-ai/opentelemetrys-genai-semantic-conventions-are-not-stable-yet-heres-what-actually-shipped-in-2026-3mke) (secondary)
- OTel-maintained GenAI instrumentation is developed in `opentelemetry-python-contrib` under `instrumentation-genai` (e.g. `opentelemetry.instrumentation.openai_v2`) — [Greptime](https://greptime.com/blogs/2026-05-09-opentelemetry-genai-semantic-conventions)
- OpenInference (Arize/Phoenix) is its own `llm.*` schema with instrumentations in Python, JavaScript and Java. OpenLLMetry still emits some deprecated `gen_ai.prompt`/`gen_ai.completion` attributes. SDKs claiming compliance disagree on several common attributes — [DEV, GenAI semconv 2026](https://dev.to/gabrielanhaia/genai-semantic-conventions-in-2026-the-11-attributes-that-survive-across-sdks-egd); [Datadog OTel docs](https://docs.datadoghq.com/llm_observability/instrumentation/otel_instrumentation/)
- OpenAI announced on 2026-03-09 that it is acquiring Promptfoo (the open-source eval/red-team CLI, Node-based), to be integrated into OpenAI Frontier, with the OSS product suite kept open source — [OpenAI](https://openai.com/index/openai-to-acquire-promptfoo/); [TechCrunch](https://techcrunch.com/2026/03/09/openai-acquires-promptfoo-to-secure-its-ai-agents/)
- Pydantic Evals is first-class in the Pydantic stack; Vercel AI SDK has no built-in evals — [Pydantic docs](https://pydantic.dev/docs/ai/comparisons/vs-vercel-ai-sdk/)
- AI SDK 7 telemetry: `registerTelemetry()`, `@ai-sdk/otel` (GenAI conventions), Node tracing-channel events — [Vercel KB](https://vercel.com/kb/guide/vercel-ai-sdk-vs-tanstack-ai)

### Inferences
- The project emits its own spans from the journal and gateway, so hand-written `gen_ai.*` attributes work equally in both languages. Auto-instrumentation is a nice-to-have.
- Scripted fake models for fast tests are easy in both: Pydantic AI ships `TestModel`/`FunctionModel` and the AI SDK ships `MockLanguageModelV*` (prior knowledge, not re-verified). Inspect (UK AISI) and DeepEval are Python-only (prior knowledge).
- Promptfoo is now owned by a model provider, a mild neutrality concern for a provider-neutral platform. It's language-agnostic (YAML/CLI), so it doesn't favour either stack.

### Gaps
- No 2026 primary data for Inspect, DeepEval or Braintrust versions. No check of Phoenix's current JS vs Python instrumentation coverage.

## 5. Postgres, job queues and durable execution libraries

### Takeaway
Both languages have mature Postgres drivers and Postgres-native queues: procrastinate and pgqueuer for Python, graphile-worker and pg-boss for TS. DBOS has first-class Python and TS SDKs on Postgres, which can interoperate. Temporal and Restate have SDKs in both. Inngest and Vercel Workflows are TS-first. This category doesn't decide the language. The project's own journal (M14) will likely be hand-rolled SQL either way.

### Cited Findings
- pg-boss (Node): Postgres-only, uses SKIP LOCKED; transactional enqueue, cron, retries with backoff, priorities, DLQs, queue policies, dashboard, ORM transaction adapters. Graphile Worker (Node): own schema, SQL function to enqueue (callable from triggers), folder-of-task-functions design, sleeps and external events — [Queuert pg-boss comparison](https://kvet.github.io/queuert/comparison/pg-boss/); [pistack 2026-11-03 roundup](https://www.pistack.xyz/posts/2026-11-03-postgres-job-queues-graphile-worker-pgmq-river-pgqueuer/); [PostGraphile docs](https://postgraphile.org/postgraphile/background-tasks)
- pgqueuer (Python) is one of the "four serious Postgres-native options in 2026" (with Graphile Worker, pgmq, River), dispatching via LISTEN/NOTIFY plus polling — [pistack roundup](https://www.pistack.xyz/posts/2026-11-03-postgres-job-queues-graphile-worker-pgmq-river-pgqueuer/)
- DBOS Transact exists for Python and TypeScript (TS v2.0 was a lighter rewrite that works with Express and similar frameworks). State lives in the app's own Postgres. A TS client can enqueue workflows that a Python worker executes through the shared database — [DBOS TS v2](https://dbos.dev/blog/dbos-transact-v2-typescript); [DBOS interop](https://dbos.dev/blog/making-languages-interoperable-with-postgres); [PyPI dbos](https://pypi.org/project/dbos)
- Pydantic AI integrates natively with DBOS and Temporal (see §3)

### Inferences
- Python: psycopg 3 (async, COPY, pipeline mode, LISTEN/NOTIFY via `notifies()`) or asyncpg (fastest, native LISTEN), plus SQLAlchemy 2 or raw SQL, and Alembic for migrations. TS: node-postgres (`pg`) or postgres.js, Kysely or Drizzle for typed SQL, and Drizzle Kit or graphile-migrate. All mature (prior knowledge, not re-verified).
- RLS per team needs `SET LOCAL app.team_id` per transaction. That's equally simple with psycopg and `pg`, but connection-pool discipline matters in both.
- procrastinate (Python; Django/psycopg; LISTEN/NOTIFY) exists and is maintained (prior knowledge; not covered by results).

### Gaps
- No 2026 release data for procrastinate, pgqueuer, asyncpg, Drizzle or Kysely. No primary parity check of DBOS Python vs TS features.

## 6. Client libraries for Mattermost, Gitea, Redmine, BookStack

### Takeaway
Client libraries matter little: the platform wraps each system in its own MCP server with a small, explicit tool surface, so typed raw HTTP (httpx or fetch) plus a few schemas is enough. Python has a few more ready-made clients (python-redmine, mattermostautodriver generated from the OpenAPI spec). Mattermost's own JS client (`@mattermost/client`) is official (prior knowledge).

### Cited Findings
- `mattermostdriver` (Python) has a websocket via `init_websocket(handler)`. `mattermostautodriver` is a fork that generates all endpoints from Mattermost's OpenAPI spec and tracks official releases (latest seen 11.7.0), with websocket keepalive and reconnect options. An asyncio variant exists — [PyPI mattermostdriver](https://pypi.python.org/pypi/mattermostdriver); [PyPI mattermostautodriver](https://pypi.org/project/mattermostautodriver/11.7.0/); [PyPI mattermostdriver-asyncio](https://pypi.python.org/pypi/mattermostdriver-asyncio)
- The repo's current coding-agent MCP servers mix languages: the Mattermost and Redmine servers are Python (`uvx`), BookStack is npm, Gitea is Go — `.agents/AGENTS.md` in this repo

### Inferences
- Mattermost's official webapp and `@mattermost/client`/`@mattermost/types` are TypeScript, which gives typed WebSocket event shapes for free (prior knowledge, not re-verified). In Python you'd type the few events you consume (`posted`, interactive actions) with Pydantic models.
- Gitea, Redmine and BookStack: Gitea publishes an OpenAPI spec, so typed clients can be generated in either language. python-redmine exists for Python. BookStack has no official client in either language (prior knowledge).

### Gaps
- `@mattermost/client` npm version and maintenance weren't verified this session.

## 7. Typing and runtime validation

### Takeaway
Both stacks reach "validated at the boundary, typed inside": Pydantic v2 plus pyright, or TS strict plus Zod v4 (Standard Schema). TypeScript's type system is checked everywhere by default and its checker is now fast (TS 7, Go-native). Python's checkers are fragmented (pyright/basedpyright mature; ty beta; Pyrefly 1.0), but Pydantic is the strongest runtime validator and JSON-Schema generator for tool inputs.

### Cited Findings
- TypeScript 7.0 (native Go port, "10x faster") released 2026-07-08 under the `typescript` package with `tsc` entry point. Beta 2026-04-21, RC 2026-06-18. Stable programmatic API expected in 7.1 — [TypeScript devblog](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/); [InfoQ](https://infoq.com/news/2026/08/typescript-7-released/); [DEV](https://dev.to/morellodev/typescript-7-is-here-the-compiler-got-rewritten-in-go-53cn)
- Astral's `ty` beta released 2025-12-16. Astral claims 10–60x faster than mypy/Pyright uncached, 80x on incremental (vendor benchmark). Not yet feature-complete. Pyrefly reportedly reached 1.0.0 in May 2026 with higher typing-spec conformance; basedpyright is described as the most mature — [Astral blog](https://astral.sh/blog/ty); [Simon Willison](https://simonwillison.net/2025/Dec/16/ty/); [Posit: choosing Positron's type checker, 2026-03-31](https://positron.posit.co/blog/posts/2026-03-31-python-type-checkers)
- A pydevtools handbook page is titled "ty: Python Type Checker by OpenAI", which suggests Astral (uv/ruff/ty) is now under OpenAI — [pydevtools](https://pydevtools.com/handbook/reference/ty.md) (not verified with a primary source)
- MCP TS SDK v2 accepts Standard Schema (Zod v4 etc.); the v2.4.0 notes reference `z.int()` and `outputSchema` from `z.object(...).meta({id})` — [MCP blog](https://blog.modelcontextprotocol.io/posts/sdk-betas-2026-07-28/); [typescript-sdk releases](https://github.com/modelcontextprotocol/typescript-sdk/releases)

### Inferences
- For an agent platform, the correctness risk sits at runtime boundaries: model-produced tool arguments, webhook payloads, journal replay deserialization. Both Pydantic and Zod handle that well. Python's risk is weaker static coverage of non-Pydantic code (untyped dicts, `Any` from libs). TypeScript's risk is `any` and JSON casts (`as Foo`) that skip validation.
- With coding agents writing most of the code, a fast, strict checker in the loop acts as a guardrail. TS 7 plus `strict` gives that out of the box. Python needs pyright/basedpyright `strict` set up deliberately.

### Gaps
- No empirical study found comparing defect rates of Python+Pydantic vs TS+Zod in agent systems.

## 8. Concurrency and runtime

### Takeaway
Both fit the workload: I/O-bound, one WebSocket, many concurrent runs that mostly wait on LLM and HTTP calls, waits of days held in Postgres rather than in memory. Node's single event loop is the more forgiving default. asyncio is fine if the code stays fully async (asyncpg/psycopg async, httpx), since one blocking call stalls every run in the process.

### Cited Findings
- No 2026 primary benchmark found. One practitioner post argues the language choice for agent infrastructure matters (Go/Python/TS) but offers opinion, not data — [Level Up Coding](https://levelup.gitconnected.com/go-python-or-typescript-for-agent-infrastructure-the-wrong-answer-is-it-doesnt-matter-e46ae10316ab) (opinion)

### Inferences
- Long human-approval waits are rows in the journal plus LISTEN/NOTIFY wake-ups, not live coroutines, so runtime choice doesn't affect them.
- Python 3.14 free-threading is irrelevant here (I/O-bound). Node worker threads are rarely needed. CPU-heavy work (embeddings, reranking) would favour Python only if done locally, and it isn't in scope (prior knowledge).
- asyncio pitfalls coding agents commonly introduce: sync `requests` calls, sync DB drivers, forgetting `await`. Ruff's async rules (ASYNC1xx) catch some. Node has no such sync/async split for I/O.

### Gaps
- No measured comparison of asyncio vs Node for many concurrent long-lived agent runs.

## 9. Productivity with AI coding agents; test, type-check and monorepo tooling

### Takeaway
Weak but consistent evidence: typed languages help AI-assisted coding (GitHub links TypeScript's rise to #1 with AI). Both languages are top-tier for code-generation quality. Tooling speed favours neither now: uv/ruff (Python) and TS 7/vitest/pnpm (TS) are all fast. uv workspaces are simpler than pnpm+turborepo for a 5-package repo.

### Cited Findings
- GitHub Octoverse 2025: TypeScript became the most-used language on GitHub by monthly contributors in Aug 2025 (2,636,006, ~42k ahead of Python), adding 1M+ contributors in a year. GitHub attributes this partly to AI-assisted development favouring typed languages — [GitHub Octoverse 2025](https://github.blog/news-insights/octoverse/octoverse-a-new-developer-joins-github-every-second-as-ai-leads-typescript-to-1/); [Visual Studio Magazine](https://visualstudiomagazine.com/Articles/2025/10/31/TypeScript-Tops-GitHub-Octoverse-as-AI-Era-Reshapes-Language-Choices.aspx)
- TypeScript 7 type checking is ~10x faster than TS 5.x/6.x — [TypeScript devblog](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/)
- ty is claimed much faster than pyright (vendor benchmarks), but it's beta — [Astral blog](https://astral.sh/blog/ty)

### Inferences
- pytest (with pytest-asyncio or anyio) vs vitest: both run module-level tests in seconds. vitest has watch mode and native ESM/TS. pytest has the richer fixture model, useful for Postgres test databases (prior knowledge).
- Monorepo: a uv workspace (one lockfile, `uv run --package`) needs no extra build orchestrator. In TS, pnpm workspaces plus tsconfig project references are enough; turborepo is optional at this size. ESM-only requirements (MCP TS v2, AI SDK 7) remove most CJS/ESM pain if the repo is ESM from day one.
- Coding agents in this repo already have Python-oriented setup planned (`uv`, ruff, pytest skills in `.agents/AGENTS.md`). The repo's coding-agent tooling already needs both uv and Node.

### Gaps
- No controlled study found on LLM code-generation quality in Python vs TypeScript for 2025–2026 models. Benchmarks like SWE-bench are Python-heavy, and multilingual variants exist, but no clean head-to-head was found this session.

## 10. Packaging, Docker images and reviewer experience

### Takeaway
Roughly equal. Typical images: python:3.13-slim + uv-installed deps ≈ 150–250 MB; node:22-slim + pruned prod deps ≈ 200–300 MB; distroless or alpine smaller in both. Startup is sub-second to a couple of seconds either way. For a reviewer running a zip with `docker compose up`, the host language doesn't matter. What matters is a lockfile, pinned base images and multi-stage builds.

### Cited Findings
- AI SDK 7 requires Node.js 22; MCP TS v2 requires Node 20+ and is ESM-only — [Vercel KB](https://vercel.com/kb/guide/vercel-ai-sdk-vs-tanstack-ai); [MCP blog](https://blog.modelcontextprotocol.io/posts/sdk-betas-2026-07-28/)

### Inferences
- Image-size figures above are prior knowledge, not measured in this session. Mark them as estimates.
- Python native wheels (asyncpg, pydantic-core) need matching platform wheels. Build images for linux/amd64 and arm64 so reviewers on Apple Silicon don't hit emulation. The same applies to any native Node module.

### Gaps
- No measured image sizes or cold-start times for this stack.

## 11. Industry and hiring trends (2025–2026)

### Takeaway
TypeScript overtook Python as GitHub's most-used language in Aug 2025, but Python still dominates AI projects: nearly half of new AI repos are primarily Python. Practitioner opinion converges on "Python for agent back ends and evals, TypeScript when the agent lives inside a web product". This platform is the former.

### Cited Findings
- Octoverse 2025: Python grew to ~2.6M contributors (+48% YoY), and "nearly half of all new AI projects on GitHub" were primarily Python (Aug 2025). Python held the #1 spot from April 2024 to July 2025 — [GitHub Octoverse 2025](https://github.blog/news-insights/octoverse/octoverse-a-new-developer-joins-github-every-second-as-ai-leads-typescript-to-1/); [@IT](https://atmarkit.itmedia.co.jp/ait/spv/2601/02/news013.html)
- Practitioner blogs (2026): Python for production LLM pipelines and multi-agent systems; TypeScript for product-embedded agents (browser copilots, serverless). Several recommend hybrid setups — [Kunal Ganglani](https://www.kunalganglani.com/blog/python-vs-typescript-for-ai); [Blaxel](https://blaxel.ai/blog/typescript-vs-python-ai-agents) (vendor); [DEV, agent teams Python vs TS 2026](https://dev.to/aicomag/building-agent-teams-with-python-vs-typescript-in-2026-25cp)

### Inferences
- Foo Corp hasn't stated a language preference (no evidence in the repo). A reviewer is likely comfortable with either.

### Gaps
- Stack Overflow 2025/2026 survey numbers and the LangChain State of AI Agents language split weren't retrieved this session.

## 12. Recommendation for this project (opinionated)

### Takeaway
**Choose Python** (uv workspace, as planned): Python 3.13, the official `mcp` v2 `MCPServer` (or FastMCP 3.x, pick one), Pydantic v2 everywhere, Pydantic AI's model layer or thin adapters over the official Anthropic and OpenAI SDKs for the gateway (not LiteLLM), psycopg 3 async with raw SQL for the journal and queue, pytest, and basedpyright/pyright strict in CI with ruff. The deciding factors are evals and fake-model testing, Pydantic for tool-schema validation, Pydantic AI's durable-execution integrations as reference designs, and matching the coding-agent setup already planned. TypeScript would be a close second, not a mistake.

### Cited Findings
- Python-only strengths that this project uses directly: Pydantic Evals; Pydantic AI's durable integrations (DBOS, Temporal, Restate, Prefect); Pydantic validation for typed agents; OTel GenAI instrumentation developed first in Python contrib — [Pydantic comparison](https://pydantic.dev/docs/ai/comparisons/vs-vercel-ai-sdk/); [Pydantic durable execution](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/); [Greptime](https://greptime.com/blogs/2026-05-09-opentelemetry-genai-semantic-conventions)
- TypeScript strengths: MCP features land first (Skills, gateway event forwarding; Python lacks tasks/DPoP); fast strict checker (TS 7); AI SDK 7 with OTel and an MCP client built in — [typescript-sdk releases](https://github.com/modelcontextprotocol/typescript-sdk/releases); [python-sdk releases](https://github.com/modelcontextprotocol/python-sdk/releases); [TS 7](https://devblogs.microsoft.com/typescript/announcing-typescript-7-0/); [Vercel KB](https://vercel.com/kb/guide/vercel-ai-sdk-vs-tanstack-ai)

### Inferences
- **What changes in scope and effort:** little. Most of the work (journal, queue, RLS, policy gateway, redaction, Mattermost intake, four MCP servers) is custom code over Postgres and HTTP, and both languages have mature primitives. Expect a ±10% effort difference at most, not a re-scope.
- **Risks with Python, and mitigations:**
  - asyncio blocking calls: ruff ASYNC rules, async-only drivers.
  - Weaker static typing: pyright strict in CI, Pydantic at every boundary.
  - MCP SDK lag: pin versions; don't depend on tasks or DPoP.
  - Supply chain: `uv lock` with hashes, no LiteLLM, pinned images.
  - Two "FastMCP"s: pick one and record it.
- **Risks with TypeScript:**
  - Thinner eval tooling: you'd build the eval harness yourself or use promptfoo, now OpenAI-owned.
  - Framework churn: AI SDK went 5→6→7 between 2025 and 2026; Mastra pins AI SDK majors.
  - ESM-only migrations.
  - Agent frameworks' JS versions trail their Python versions (OpenAI Agents, ADK).
- **What would flip it to TypeScript:**
  - (a) A web UI becomes in scope (admin console, approval UI beyond Mattermost buttons), so one language spans front and back end.
  - (b) Foo Corp's engineers or reviewers are mainly TS/Node.
  - (c) MCP features that only TS has become requirements, e.g. MCP tasks for long-running tools, Skills over MCP to distribute platform-agent skills, or DPoP.
  - (d) AQ1 picks Vercel AI SDK/Mastra, or a Vercel Workflows-style durable agent, as the loop.
  - (e) The developer is notably faster in TS.
- **What would strengthen Python:**
  - Pydantic AI picked as the loop with DBOS or a custom durability capability.
  - Evals with Inspect or pydantic-evals required.
  - Any local ML (embeddings, rerankers) for BookStack/wiki retrieval.

### Gaps
- No primary evidence on reviewer or Foo Corp language preference. The recommendation assumes none.
