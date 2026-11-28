# Eval tools: verified facts (collected 2026-11-28)

Legend: **V** = verified first-hand from the cited primary source; **U** = unverified / inferred. Quotes are short excerpts.

## Versions and ownership (V, from PyPI JSON / npm registry / GitHub API, 2026-11-28)

| Package | Version | Released | Licence | Owner |
|---|---|---|---|---|
| promptfoo (npm) | 0.126.0 | 2026-11-18 | MIT | promptfoo/promptfoo (27.8k stars, 1,099 open issues); OpenAI acquisition announced 2026-03-09 |
| promptfoo (PyPI wrapper) | 0.2.0 | 2026-09-18 | MIT | runs `npx promptfoo@latest`, needs Node >= 22.22.0 |
| pydantic-evals | 2.77.0 | 2026-11-28 (today) | MIT | pydantic/pydantic-ai monorepo, versioned in lockstep with pydantic-ai 2.77.0 |
| arize-phoenix (server) | 22.1.0 | 2026-11-26 (v22.0.0 on 2026-11-20) | Elastic-2.0 | Arize AI |
| arize-phoenix-evals | 3.10.0 | 2026-11-10 | Elastic-2.0 | Arize AI |
| arize-phoenix-client | 3.8.0 | 2026-11-23 | Apache-2.0 | Arize AI |
| arize-phoenix-otel | 0.17.3 | 2026-11-06 | Apache-2.0 | Arize AI |
| openinference-instrumentation-pydantic-ai | 0.1.40 | 2026-11-21 | Apache-2.0 | Arize AI |
| inspect-ai | 0.3.292 | 2026-11-23 | MIT | UKGovernmentBEIS/inspect_ai: "developed by the UK AI Security Institute and Meridian Labs" |
| deepeval | 4.3.6 | 2026-11-25 | Apache-2.0 | Confident AI (confident-ai/deepeval) |

Python: pydantic-evals, inspect-ai >=3.11; Phoenix packages >=3.11,<3.16; deepeval >=3.10,<4.0.

## 1. Promptfoo

### OpenAI acquisition (V)
- https://openai.com/index/openai-to-acquire-promptfoo/ (dated "March 9, 2026"): the team will "continue building the open-source project"; tech goes into OpenAI Frontier; "subject to customary closing conditions". It says nothing about the licence or self-hosting.
- https://www.promptfoo.dev/blog/promptfoo-joining-openai/ (March 9, 2026): "Promptfoo will remain open source and we will continue to serve users and customers." "We will continue to maintain the open-source suite as a best-in-class red teaming, static scanning, and evals tool". It also says Promptfoo will keep supporting "a diverse range of providers and models". It doesn't mention the MIT licence or self-hosting.
- Closing: **U.** I found no announcement that the deal closed. Signs of OpenAI involvement: a PR author handle `mldangelo-oai` (PR #12128) and the GitHub repo still MIT under the `promptfoo` org. That a pledge kept the "current licence" is only a press claim (thenextweb), not in the primary sources.

### Runtime (V)
- https://www.promptfoo.dev/docs/installation/: "Promptfoo requires Node.js `22.22.0` or newer. Node.js 24 LTS is recommended." Install via npm, npx or brew. Docker image `ghcr.io/promptfoo/promptfoo`.
- The pip package is only a wrapper: "It requires **Node.js 22.22.0 or newer** and executes `npx promptfoo@latest` under the hood" (https://pypi.org/project/promptfoo/).

### Calling a Python agent (V, https://www.promptfoo.dev/docs/providers/python/)
- `id: 'file://my_provider.py'` or `'file://my_provider.py:fn'`. Sync or async `call_api(prompt, options, context)`. `context` has `vars`, `prompt` and `test` (red team adds `test.metadata.pluginId/strategyId`).
- Returns `output` or `error`, plus optional `tokenUsage`, `cost`, `cached`, `latencyMs`, `metadata`, `guardrails`, etc. There is no return field for tool calls; they must come from traces.
- Python is found via `pythonExecutable` > `PROMPTFOO_PYTHON` > `python`/`python3`. The docs don't mention uv; point `pythonExecutable` at `.venv/bin/python` (U: works with a uv venv, untested).
- Persistent workers: the script "is loaded once when the worker starts". Default is 1 worker per provider (`workers: N` / `PROMPTFOO_PYTHON_WORKERS`); no state is shared across workers.
- Default timeout 5 min; a worker is restarted after a timeout.
- The HTTP provider is the alternative if the agent runs as a service (U: not fetched).
- Python provider responses are cached: PR #12219 (open) "On a cache miss, Python and Ruby providers were awaiting `cache.set`" (https://github.com/promptfoo/promptfoo/pull/12219).

### Tests and assertions (V)
- Tests are YAML in `promptfooconfig.yaml` or external files: `tests: [file://basic_tests.yaml, file://edge_cases/*.yaml]`. CSV/XLSX/JSON/JSONL/Google Sheets also work, and Python/JS generators via `file://gen.py:create_tests` (https://www.promptfoo.dev/docs/configuration/test-cases/). This suits non-developers writing YAML.
- Assertions (https://www.promptfoo.dev/docs/configuration/expected-outputs/):
  - deterministic: equals, contains, regex, is-json, `python`/`javascript` (file://), `tool-call-f1`, `is-valid-openai-tools-call`
  - model-graded: `llm-rubric`, `g-eval`, `factuality`, `trajectory:goal-success`
  - trace: `trace-span-count`, `trace-span-duration`, `trace-error-spans`, `trajectory:tool-used`, `trajectory:tool-args-match` (partial/exact), `trajectory:tool-sequence` (in_order/exact), `trajectory:step-count`, `skill-used`
  - scoring: weights, a test-level `threshold`, `assert-set`

### Traces (V, https://www.promptfoo.dev/docs/tracing/)
- Built-in OTLP receiver: `tracing.enabled: true` plus an `otlp.http` block; port 4318, loopback, JSON and protobuf.
- Promptfoo passes a W3C `traceparent` to providers. "When tracing is enabled, Promptfoo creates a separate trace for each test-case execution." The docs include a Python example with `OTLPSpanExporter` and `start_as_current_span`.
- Forwarding to external collectors via `forwarding` (Jaeger/Tempo/Honeycomb named; Phoenix not named, **U**). It can also pull traces from Tempo, Braintrust and Langfuse.
- Attribute extraction, from source `src/tracing/toolAttributes.ts`:
  - tool name: `tool.*`, `function.*`, `ai.toolCall.*`, `gen_ai.tool.name`, `agent.tool*`
  - args: `gen_ai.tool.call.arguments` and `tool.arguments`/`.args`/`.input`
- Pydantic AI's default instrumentation (version 5) writes `gen_ai.tool.call.arguments` (pydantic_ai/_instrumentation.py), so native Pydantic AI spans should match (**U**: not run).
- OpenInference TOOL spans: `tool.name` matches, but the args key `tool.parameters` is NOT in Promptfoo's list (inferred from source, **U** at runtime).
- Limits named in the docs:
  - "Cached responses emit no `gen_ai.turn` spans"
  - `redactAttributes` uses substring matching
  - built-in spans truncated to 4KB
  - overlapping evals share one receiver
  - so caching and trace assertions may interact badly (**U**)
- Open bug #12404 (2026-11-12): `trajectory:tool-used` with only `max: 0` "can never pass", which breaks the natural "must not call tool X" check (https://github.com/promptfoo/promptfoo/issues/12404).
- Closed #10928 (fixed 2026-11-06): Python provider hung or exited 13 with no output after a worker crash or timeout.

### Local loop (V, https://www.promptfoo.dev/docs/usage/command-line/, /docs/configuration/caching/)
- Cache on by default at `~/.promptfoo/cache`, TTL 14 days (`PROMPTFOO_CACHE_TTL`), `--no-cache`, `PROMPTFOO_CACHE_PATH`. "Error responses are not cached".
- Filters:
  - `--filter-pattern <regex on description>`
  - `-n/--filter-first-n`
  - `--filter-failing <eval id|path>`
  - `--filter-metadata key=value`
  - `--filter-sample N`
- `--repeat N`, `-w/--watch` ("Watch for changes in config and re-run"), `-j/--max-concurrency`.
- `promptfoo view` gives a local browser UI. Results live in local SQLite `~/.promptfoo/promptfoo.db` (self-hosting doc). The self-hosted server has "No built-in authentication or SSO" and runs 1 replica only (https://github.com/promptfoo/promptfoo/blob/main/site/docs/usage/self-hosting.md).
- Fake model offline: any Python provider can return canned output; there's also an `echo` provider (**U**, not fetched).

### CI (V)
- `eval` exits `100` "when there is at least 1 test case failure" (or the pass rate is below the threshold) and `1` for other errors.
- `PROMPTFOO_PASS_RATE_THRESHOLD` (percent, default 100) and `PROMPTFOO_FAILED_TEST_EXIT_CODE`.
- `-o` writes csv, txt, json, jsonl, yaml, html, xml, `junit.xml`. `--share`/`--no-share`.
- GitHub Action `promptfoo/promptfoo-action@v1` (Gitea compatibility **U**; the CLI alone suffices).

### Red teaming (V, https://www.promptfoo.dev/docs/red-team/plugins/, /strategies/, /troubleshooting/data-handling/)
- Plugins: `indirect-prompt-injection` (config `indirectInjectionVar: <var>` injects payloads into the untrusted variable), `data-exfil`, `rbac`, `bola`, `bfla`, `cross-session-leak`, `pii:*`, `prompt-extraction`, `tool-discovery`, `excessive-agency`, `ssrf`, `agentic:memory-poisoning`, `mcp`.
- Strategies: `indirect-web-pwn`, `jailbreak`, `jailbreak:tree`, `crescendo` (local); `goat`, `jailbreak:meta`, `jailbreak:hydra` (🌐).
- **Remote-only in Community edition (🌐 = "uses remote inference in Promptfoo Community edition"):** `indirect-prompt-injection`, `data-exfil`, `bola`, `bfla`, `ssrf`, `agentic:memory-poisoning`, `mcp`, `harmful:*`. The data-handling page says "Some plugins require Promptfoo's hosted inference and cannot run locally" and lists indirect prompt injection, BOLA and BFLA.
- Local (no 🌐): `rbac`, `cross-session-leak`, `pii:*`, `prompt-extraction`, `tool-discovery`, `excessive-agency`.
- Hosted generation sends the purpose, prompts, target responses and "Your email (for usage tracking)".
- `PROMPTFOO_DISABLE_REMOTE_GENERATION=true` "is not a network isolation guarantee"; it does not disable telemetry, account/licence checks or sharing. `PROMPTFOO_DISABLE_REDTEAM_REMOTE_GENERATION` covers red team only. Full air-gap is "Promptfoo Enterprise On-Prem".
- Takeaway: the key indirect-injection and exfil generators need Promptfoo's cloud in OSS. Hand-written static YAML injection cases plus a local grader still work.

### Telemetry (V, https://www.promptfoo.dev/docs/configuration/telemetry/)
- "collects basic usage telemetry by default": commands and assertion types, plus email/user ID if logged in. "does not include prompts, model outputs, test cases".
- Disable with `PROMPTFOO_DISABLE_TELEMETRY=1`. The update check hits npm; disable with `PROMPTFOO_DISABLE_UPDATE=1`.

### Phoenix integration
- None native. Trace forwarding over OTLP is plausible (Phoenix accepts OTLP) (**U**). Eval results stay in Promptfoo's DB and UI.

## 2. pydantic-evals

Sources are the repo docs (https://github.com/pydantic/pydantic-ai/tree/main/docs/evals; site https://pydantic.dev/docs/ai/evals/evals/).

### Basics (V)
- "a code-first Python framework for evaluating LLM apps and agents: score outputs and tool-call trajectories on datasets or live traffic".
- Model: Dataset → Case(inputs, expected_output, metadata, evaluators) → `dataset.evaluate(task)` / `evaluate_sync` → `EvaluationReport`.
- Docs say "`pydantic-evals` does not depend on `pydantic-ai`", BUT PyPI 2.77.0 `requires_dist` includes `pydantic-ai-slim==2.77.0` (V). The docs are stale; it is pinned in lockstep.

### YAML datasets (V, docs/evals/how-to/dataset-serialization.md)
- "YAML is the recommended format". `dataset.to_file('x.yaml')` also writes `x_schema.json` for IDE autocomplete (`# yaml-language-server: $schema=...`). Load with `Dataset.from_file`.
- Evaluators are named in YAML (`- IsInstance: str`, `- EqualsExpected`); custom ones load via `custom_evaluator_types`.
- Non-developers can write cases and evaluator specs in YAML. Python code still defines the task and custom evaluators.

### Evaluators (V)
- Built-in: EqualsExpected, Equals, Contains, IsInstance, MaxDuration, LLMJudge, GEval, HasMatchingSpan, report-level evaluators.
- Agentic (docs/evals/evaluators/agentic.md), "all deterministic, never call an LLM":
  - `ToolCorrectness(expected_tools, allow_extra)` (multiset)
  - `TrajectoryMatch(expected_trajectory, order='exact'|'in_order'|'any_order')` (LCS/F1)
  - `ArgumentCorrectness(tool_name, expected_arguments, match_mode='subset'|'exact', occurrence)`
  - `MaxToolCalls`, `MaxModelRequests`
- These need the logfire SDK (`pydantic-evals[logfire]`): "No Pydantic Logfire account is needed: the SDK captures spans locally."
- They see only locally executed tools: "Native tools ... don't produce local spans".
- Deferred calls (`ApprovalRequired`/`CallDeferred`) are "never counted". That matters for approval-gated tools.
- With `include_content=False`, `ArgumentCorrectness` fails. The workaround is to return `result.all_messages()` and check `ToolCallPart`s in a custom evaluator.
- `HasMatchingSpan(query=SpanQuery)` matches name, attributes, status and duration, with `not_`, ancestor and descendant conditions (docs/evals/evaluators/span-based.md).

### Local loop (V from dataset.py signature; U where noted)
- `evaluate(..., max_concurrency=None (all concurrent), repeat=1, retry_task, retry_evaluators, progress, lifecycle)`.
- No CLI, no built-in result cache, no watch mode, no case filter flag: grep of dataset.py found no cache or filter; the case `name` "can be used to filter cases". Running one case means building a sub-Dataset in Python, or wrapping it in pytest `-k` (**U** pattern).
- Offline: pair with Pydantic AI `FunctionModel`/`TestModel`. Spans are captured in process, so no network is needed (consistent with docs; not run).
- Viewer: terminal `report.print()` or Logfire web UI (SaaS). No local web viewer.

### CI (V/U)
- No exit code, threshold or JUnit built in (reporting module has `averages()`, `failures_table`, baseline diff; no junit). The gate must be a pytest test or script asserting on the report (**U** design).
- `_ci_provenance.py` tags experiment spans with OTel `vcs.*`/`cicd.*` for GitHub Actions and GitLab CI. Gitea isn't detected, but `PYDANTIC_EVALS_GIT_COMMIT_SHA`/`_BRANCH` override.

### Online evals (V, docs/evals/online-evaluation.md)
- `@evaluate(...)` decorator, or the `OnlineEvaluation` capability for Pydantic AI agents.
- `OnlineEvaluator(evaluator, sample_rate=0.01)` gives per-evaluator sampling. Runs in the background.
- Each result is emitted as an OTel log event `gen_ai.evaluation.result` (GenAI semconv, "development" stability), parented to the evaluated span. Sinks (`CallbackSink`, custom `EvaluationSink`) are extra.
- Whether Phoenix displays `gen_ai.evaluation.result` log events: **U** (Phoenix is trace-centric; likely not shown as annotations).

### Red teaming
- None built in (**U**: none found in the docs list). Injection cases must be hand-written.

### Phoenix integration (V, Phoenix docs integrations/python/pydantic/pydantic-evals.mdx)
- The documented pattern pulls spans with `client.spans.get_spans_dataframe`, runs pydantic-evals, then pushes results with `client.spans.log_span_annotations_dataframe(...)`.
- No native "pydantic-evals experiment → Phoenix experiment" bridge found (**U**).

## 3. Arize Phoenix (datasets / experiments / evals)

### Licence and privacy (V)
- docs/phoenix/self-hosting/license.mdx: "released under the **Elastic License 2.0 (ELv2)**"; "Self-hosting ... is free and fully permitted"; "There are no feature gates".
- privacy.mdx: self-hosted "is fully private". The default telemetry is UI web analytics only; `PHOENIX_TELEMETRY_ENABLED=false` turns it off.
- `PHOENIX_ALLOW_EXTERNAL_RESOURCES=false` for air-gap: no telemetry, fonts, PXI web access, sandbox download, update check or price fetch.

### Datasets and experiments (V, phoenix-client source)
- `client.datasets.create_dataset(name, examples | dataframe | csv_file_path, input_keys, output_keys, metadata_keys, split_keys, span_id_key, ...)`. There's no YAML loader; you parse YAML yourself.
- `client.experiments.run_experiment(dataset, task, evaluators, experiment_name, dry_run: bool|int, repetitions=1, retries=3, timeout, rate_limit_errors)`. `dry_run` runs on a subset "without sending data to the server". Otherwise it needs a running Phoenix server.
- Results are stored in Phoenix and compared in the UI. Baseline experiments arrived on 07.07.2026. Experiment evaluators get `trace_id` (04.22.2026).

### pytest plugin (V, docs/phoenix/datasets-and-experiments/how-to-experiments/eval-ci-with-pytest.mdx; release 06.26.2026)
- `pip install "arize-phoenix-client[pytest]"` and `@pytest.mark.phoenix(dataset=..., evaluators=[...], repetitions=N)`.
- "the exit code of the test run becomes your CI gate". Only assertions fail tests; evaluator annotations don't.
- `PHOENIX_TEST_TRACKING=0` runs "offline: the tests execute normally but nothing is sent to Phoenix".
- `PHOENIX_TEST_REPETITIONS`, `PHOENIX_TEST_DATASET`, pytest-xdist supported. Uploads are "best-effort and never fail a test on their own".
- Each pytest case becomes a dataset example and each run an experiment run, with `git_sha` recorded.

### phoenix-evals (V, packages/phoenix-evals/src/phoenix/evals/metrics/)
- Evaluators: tool_selection, tool_invocation, tool_response_handling, correctness, faithfulness, hallucination, pii_detection, refusal, exact_match, matches_regex, precision_recall, toxicity, user_friction, completeness, document/retrieval relevance.
- Tool evaluators are LLM-judge `ClassificationEvaluator`s, not deterministic trajectory checks.
- Server-side "Code Evaluators" (05.21.2026) are written in the UI and run in a sandbox (Deno/WASM or hosted Docker sandbox, 10.13.2026) on dataset experiments.

### Online evals on live traces (V)
- **Not in released Phoenix (v22.1.0).** The 2026 release notes contain no entry saying evaluators run automatically on incoming traces.
- GitHub tracking issue #17348 (open, 2026-10-28): "Merge version-online-evals into main", with "An experimental Docker image is published from the branch". Blockers include "cannot save project evaluators" and "online eval backlog starves recent spans".
- #17349: "There are no user docs yet for project evaluators (online evals)". Planned span/trace/session evaluators with target, filter, sampling and evaluation delay.
- Today the workaround is a scheduled job: pull spans, evaluate, then `log_span_annotations`.

### Traces
- OpenInference natively. 05.15.2026: "OTel GenAI attributes are converted to OpenInference at ingest", so native Pydantic AI gen_ai spans render (V from release notes).
- 10.01.2026: failed evals appear in the trace tree.
- Phoenix has no red-team generation (**U**: none found), but it has a PII Detection evaluator that "screens tool calls and retrieved content".

## 4. Inspect AI (V unless noted)
- https://inspect.aisi.org.uk/: Python framework of Task = dataset + solver + scorer. "reads CSV, JSON, and in-memory datasets", plus HF; JSONL via `json_dataset` (no YAML loader found).
- Agents:
  - Agent Bridge (https://inspect.aisi.org.uk/agent-bridge.html) supports Pydantic AI and includes "a native Pydantic AI agent" example. It routes OpenAI, Anthropic and Google API calls to the Inspect model.
  - Tools the agent runs itself "appear only in the model calls, as reported by the agent". Inspect does not record them as tool events.
- Offline: `mockllm/model` provider with `custom_outputs` (iterable, generator or callable) (src/inspect_ai/model/_providers/mockllm.py). With the bridge, the model under test is Inspect's, so a Pydantic AI FunctionModel isn't used (**U**).
- Local loop (https://inspect.aisi.org.uk/options.html, /caching.html):
  - `--limit 10` or `10-20`, `--sample-id 44,63`
  - `--epochs N` (repeats), `--max-samples`, `--max-connections`
  - `--cache 1D` (local model-output cache, default 1 week, `INSPECT_CACHE_DIR`, `inspect cache prune/clear`)
  - `--fail-on-error`, `--retry-on-error`
  - logs in `./logs` (`eval`/`json` formats)
  - `inspect view` local web viewer with live view, plus a VS Code extension
- CI: no documented exit codes or pass-rate threshold (**U**; needs a script over logs). No JUnit found.
- Trajectory: no built-in trajectory or tool-args scorer found (**U**). Custom scorers read `state.messages`.
- OTel: none. Inspect has its own JSONL trace logs (`inspect trace`), not OTel (**U**: no OTel exporter found).
- Red team: no generator. `inspect_evals` ships the AgentDojo prompt-injection benchmark (src/inspect_evals/agentdojo/), which runs fixed environments, not your agent.
- Telemetry: opt-in only. The `INSPECT_TELEMETRY` env var points at a user package ("eval logs and token usage will be recorded by the provider") (src/inspect_ai/hooks/_legacy.py).
- Strength: sandboxing (Docker, k8s, ...) and frontier-eval tooling. That's less relevant here (no code execution, D14).

## 5. DeepEval (brief, V from repo docs unless noted)
- Python pytest-style: `deepeval test run test_x.py` with `-n` (processes), `-c` (cache), `-r N` (repeats), `--ignore-errors`, `-d failing` (display). Failing metrics fail the build. A `flaky=True` case or metric only warns (docs/content/docs/evaluation-flags-and-configs.mdx, evaluation-unit-testing-in-ci-cd.mdx).
- Datasets: "Confident AI, a CSV, or a JSON file". No YAML found.
- `ToolCorrectnessMetric(tools_called, expected_tools, evaluation_params=[INPUT_PARAMETERS, OUTPUT], should_consider_ordering)`.
- Pydantic AI integration auto-instruments "every agent run, every tool call, and every LLM call" as a span. Tracing "works locally with no account".
- Red teaming is now in deepeval (`deepeval.red_team`):
  - `IndirectInstruction` vulnerability types: RAG Injection, Tool Output Injection, Document Embedded Instructions, Cross-Context Injection
  - also PII leakage, prompt leakage, BOLA, RBAC, excessive agency
  - the attacker/simulator model is configurable, local Ollama allowed (default `simulator_model` 'gpt-3.5-turbo-0125')
- Telemetry: PostHog on by default (event names, metric names, anonymous UUID, public IP). Opt out with `DEEPEVAL_TELEMETRY_OPT_OUT=1` (docs/content/docs/data-privacy.mdx).
- Online evals on production traces and regression dashboards are Confident AI (SaaS). `--official` needs `CONFIDENT_API_KEY`.
- Phoenix: no direct integration found (**U**).

## Cross-cutting notes for this platform (inference, U)
- Fake model with no network: pydantic-evals and Phoenix-pytest call the agent in process, so FunctionModel works directly. Promptfoo works too, with FunctionModel inside the Python provider. Inspect replaces the model via the bridge/mockllm.
- Trajectory from OTel:
  - pydantic-evals reads in-process spans (Pydantic AI native attributes).
  - Promptfoo needs the provider to export spans to its OTLP receiver with `traceparent`; it recognizes `gen_ai.tool.name`/`gen_ai.tool.call.arguments`.
  - Phoenix tool evals are LLM judges.
- Spec repo YAML written by product teams: Promptfoo YAML is the richest no-code format. pydantic-evals YAML + JSON Schema is good for cases but evaluators beyond built-ins need registered Python types.
