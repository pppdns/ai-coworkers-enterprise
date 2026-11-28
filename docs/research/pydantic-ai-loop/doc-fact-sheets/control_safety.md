# Pydantic AI: control and safety fact sheets

Source: 14 local Markdown pages in `pdocs/` (Pydantic AI docs, downloaded 2026-11-28). Facts only; "not stated" = the page does not say.

Common to every `harness_*` page (verbatim banner): "While Pydantic AI Harness is on 0.x releases, the API may change between minor releases; when it does, deprecation warnings and release-note migration guidance tell you (or your agent) exactly how to upgrade."

Field numbering per section: 1 what it is, 2 where it lives, 3 key API, 4 spec support, 5 per-run configurability, 6 state, 7 interaction with deferred tools / durable execution / sub-agents / telemetry, 8 limits and warnings, 9 maturity.

Quick index of spec support (field 4):

| Capability | In YAML/JSON agent spec? |
|---|---|
| `InputGuardrail` / `OutputGuardrail` / `ToolGuardrail` / `StreamGuardrail` | not stated (guards are Python callables) |
| `SpendLimits` | Partly: `budgets` (fixed `usd`/`tokens`, `window`, `warn_at`…), `on_unpriced`, `expose_tools`. `store`, `price`, `scope`, callable ceilings are rejected |
| `AskUser` | Only with `answerer: null` (and `timeout: null`) |
| `HandleDeferredToolCalls` | not stated (handler is a Python callable) |
| `DenyUnanswered` | not stated |
| `ApprovalReviewer` | Yes (string model, `question`, serializable `tools`, `include_conversation`, `conversation_window`) |
| `ToolCallJudge` | Yes (same plus `on_uncertain`, `denial_message`) |
| `PromptInjectionDefender` | Yes via `from_spec`; `defense` and `on_detection` only `None` |
| `ToolBudgets` / `DetectLoops` / `WrapUpAtLimits` | not stated |
| `ModelRouter` | No: "configured in Python and does not publish an AgentSpec entry" |
| `ModelFallback` | Yes (`models`, `fallback_on` by exception name, `sticky`) |

---

## 1. Guardrails (`harness_guardrails.md`)

**1. What it is.** "Guardrails run a callable you supply on the user prompt before the model sees it, on each tool call and its result, and on the final output before the caller sees it." "The callable allows, blocks, redacts, retries, or (for tool calls) defers for approval."

**2. Where.** `pydantic_ai_harness` (0.x). `pydantic_ai_harness` exports the four capabilities, `GuardrailResult`, `GuardrailError`, `InputBlocked`, `OutputBlocked`; `ToolCallInfo`, `ToolResultInfo`, `ToolBlocked`, `StreamGuardrailPart`, `detectors` come from `pydantic_ai_harness.guardrails`. Pip extra: not stated. No external service or model call unless your guard makes one (a guard "may be async, for example to call a moderation API").

**3. Key API.**
- `InputGuardrail(guard: func | Sequence[func], parallel: bool = False)`
- `OutputGuardrail(guard: func | Sequence[func])`
- `StreamGuardrail(guard: func | Sequence[func])`
- `ToolGuardrail(guard=None, result_guard=None, tools: Sequence[str] | None = None, hidden: Sequence[str] = ())` (one callable each for `guard` and `result_guard`; stack several `ToolGuardrail`s for several checks)
- `GuardrailResult.allow()`, `.block('reason')`, `.replace('cleaned')`, `.retry('instruction')`, `.approve()` ("ToolGuardrail arguments only: defer the call for human approval")
- `ToolCallInfo(name, args, tool_call_id)`, `ToolResultInfo(ToolCallInfo) + result`
- A guard returns `True` (allow), `False` (block) or a `GuardrailResult`. "Any other return value is read for truthiness with a `HarnessDeprecationWarning`, so a classifier label such as `'unsafe'` lets the value through; a future release will raise `UserError`."

```python
from pydantic_ai import Agent
from pydantic_ai_harness import GuardrailResult, InputGuardrail, OutputGuardrail


def no_secrets(prompt: str) -> bool:
    return 'api_key' not in prompt.lower()


def no_pii(output: object) -> GuardrailResult:
    if 'SSN' in str(output):
        return GuardrailResult.block('The response contained personal data.')
    return GuardrailResult.allow()


agent = Agent(
    'openai:gpt-6.1-sol',
    capabilities=[
        InputGuardrail(guard=no_secrets),
        OutputGuardrail(guard=no_pii),
    ],
)
```

**4. Spec.** Not stated. All guards are Python callables; only `tools` and `hidden` are plain name lists.

**5. Per-run.** Yes. "A guard may take a `RunContext` first for run state, such as `deps` for tenant- or role-aware policy or message history. It is detected from the signature." Example on page: `def tenant_policy(ctx: RunContext[MyDeps], prompt: str) -> bool`. `hidden` "is a static name list; for policy that depends on `deps` or arguments, use `guard`."

**6. State.** No counters or store described. A `replace` on input rewrites the prompt in message history, with a caveat: "A redaction reaches the message history only if the chain finishes: a later `block` ends it before the cleaned prompt is written back, so the original stays in the history." Tool-argument `replace`: "the message history keeps the model's original arguments."

**7. Interactions.**
- Approvals: "`approve` uses Pydantic AI's approval round trip: a call raising `ApprovalRequired` is held back, the run ends with a `DeferredToolRequests` output, and you resume it with the human's answers. Guard approvals and tools marked `requires_approval=True` arrive in the same place."
- On resume: "On the resumed run the guard runs again and `approve` is a no-op for a call the human cleared, but every other verdict applies, so a changed policy can still block an approved call. An `InputGuardrail` also runs again: with no new prompt, it screens the most recent prompt in the history."
- Two approval shapes: deferred (`GuardrailResult.approve()`; "ends, then resumes from `message_history`"; fits "HTTP APIs, queues, durable execution, anything that cannot hold a process open") vs in-process (an async guard awaits the human; "stays open; the tool call awaits"; fits "CLIs, TUIs, desktop apps, a websocket to an operator").
- "Without a guard, use `requires_approval=True` on a tool, or `ApprovalRequiredToolset` for a synchronous predicate over a toolset. Use `ToolGuardrail` when the decision is async, needs `deps`, or sits alongside other verdicts."
- Durable: "In a durable workflow or flow (Temporal, DBOS, Prefect), each guard chain is a durable operation, checkpointed as `<agent>__capability__<id>.guard` (and `.result_guard` …). Replay reuses the recorded verdict". "Each guardrail on a durable-capable agent needs an explicit, distinct `id`". "Under Temporal the guard's `RunContext` carries only its serialized fields, without `messages` or `prompt`." Under Temporal any exception type other than the listed ones "fails the activity, which is retried under its retry policy (unbounded by default)". `StreamGuardrail` "raises `UserError`" under durable execution and in a realtime session.
- Sub-agents: "Tool and sub-agent output reaches the model as data with a note saying who wrote it, so it is not screened as a prompt either." "Peer messages are not screened, so do not treat them as checked user input."
- Telemetry: "`replace` and `block` record spans on the active OpenTelemetry tracer (`guardrail redacted input`, `guardrail blocked output`, `guardrail redacted stream`, and so on) with `guardrail.*` attributes". "The replacement value and the refusal `message` are attached only when `RunContext.trace_include_content` is enabled". "The value a redaction removed is never recorded." `approve` records `guardrail deferred tool args` with `guardrail.tool_call_id`.
- Ordering: `InputGuardrail` and `ToolGuardrail` are `position='innermost'`; `ToolGuardrail` is "first among result hooks, so it sees the raw result before a capability such as `ToolOutputLimits` truncates or offloads it." `OutputGuardrail` is `position='outermost', wrapped_by=[Instrumentation]`.

**8. Limits and warnings (verbatim).**
- "`InputGuardrail` screens only the user prompt, on a run's first model request, so tool arguments and results pass unchecked without a `ToolGuardrail`."
- "History passed in `message_history` is trusted as the caller's own, metadata included."
- "A `UserPromptPart` another capability adds to the request only, such as a `SystemReminders` reminder or a `Planning` plan, is neither screened nor rewritten."
- Input `replace` raises `UserError` under `parallel=True`, on a multimodal prompt, and on a resumed run with several prompt parts.
- `result_guard` `retry`: "the tool has already run, so its side effects happened and the retry runs it again".
- "Under `run_stream()` partial chunks reach the caller first, and `block` or `replace` cannot un-send them"; `run_stream()` is not screened by `StreamGuardrail`.
- Output `block` raises `OutputBlocked`; input `block` "skip the model call; a refusal message becomes the response".
- Detectors: "Use detectors as one layer among other controls."

**9. Maturity.** Harness 0.x banner. Deprecation path for non-bool guard returns (`HarnessDeprecationWarning`). Mentions "An earlier version delivered `BackgroundTools` results as user text and screened them".

### Specific question: guardrails

**Four types and when each runs** (from the diagram description and text):
| Type | Hook | Runs |
|---|---|---|
| `InputGuardrail(guard=...)` | `wrap_model_request` | "The user prompt passes … before the model"; "on a run's first model request" |
| `ToolGuardrail(guard=...)` | `before_tool_execute` | "sees the validated arguments before the tool runs" |
| `ToolGuardrail(result_guard=...)` | `after_tool_execute` | "sees the return value before the model does"; also screens the message of a `ModelRetry` or `ToolFailed` raised while the tool runs |
| `OutputGuardrail(guard=...)` | `after_output_process` | "The final output passes … before the caller" (final output only) |
| `StreamGuardrail(guard=...)` | event stream | "holds back each text, thinking and tool-call part of the run's event stream until the part is complete" |

**What a guard can do.** Five outcomes: `allow`, `block`, `replace` (redact), `retry`, `approve` (ask a human; tool arguments only). Per position:
- Input: allow / block (graceful refusal, no model call) / replace. `retry` and `approve` not valid.
- Output: allow / block (raises `OutputBlocked`) / replace / retry (counts against output-retry budget). `approve` not valid.
- Tool args: allow / block ("skip execution; the refusal message becomes the tool result (`SkipToolExecution`)") / replace (run with substituted args) / retry (`ModelRetry`) / approve (`ApprovalRequired`).
- Tool result: allow / block ("the refusal message replaces the result") / replace / retry. No approve.
- Stream: allow / block (`OutputBlocked`) / replace (same part type; not for tool calls). `retry` and `approve` raise `UserError`.
- Hard fail: raise `InputBlocked`, `OutputBlocked`, `ToolBlocked` or your own type from the guard.

**Built-in detectors** (`pydantic_ai_harness.guardrails.detectors`, "plain functions returning a `GuardrailResult`"):
- `redact_secrets`: "rewrites vendor API keys, tokens, and whole private-key blocks out of text". Factory `secret_data(only=[...], extra={name: regex}, placeholder='***')`; default placeholder "`[redacted:{name}]`". Named patterns on the page: `aws_access_key`, `private_key`. "An AWS _secret_ access key is not in the defaults". `private_key` "matches real newlines or the escaped `\n` of a JSON or `.env` file, and covers a block pasted without its `END` marker."
- `redact_personal_data`: "rewrites emails, card numbers, IBANs, US SSNs". Factory `personal_data(only=['us_ssn', 'credit_card', 'iban'])`. `email` "matches anything shaped like an address" (breaks `git@github.com:...`). `credit_card` "matches 13 to 19 digits in any grouping, starting with 2 to 6 and passing Luhn. Some digit runs pass by chance". `iban` verifies ISO 7064 mod-97 check digits.
- `blocked_keywords(['internal-only'])`: "refuses text containing any of them".
- Adapters: `for_text(detector, on_other='allow')` for outputs; `for_tool_result_text(detector)` for tool results (checks a string `return_value` and all text in `ToolReturn.content`; "A non-text result raises by default").
- "The redactors rewrite rather than refuse".

**Prompt injection.** "A regex finds credentials by shape. It does not find prompt injection, which is ordinary language, or understand context, so a redactor will sometimes take a string that only looks like a key." On the community `PromptInjection` shield: it "matches phrases like \"ignore previous instructions\", which misses paraphrased or translated instructions and can flag text quoting an attack; for untrusted content, see Prompt Injection Defender for tool results and Artifact Scanning for persisted memory and skills."

**Tool results from MCP tools before the model sees them?** The page does not name MCP. It says `result_guard` "sees the return value before the model does" for tools that reach the execution hooks, and lists what never reaches them: "**Output tools**", "**External and deferred tools**, which the run hands back to your application in `DeferredToolRequests` before any execution hook runs, so check their arguments where your application executes them", and "**Provider-side builtin tools** such as web search". (The Tool Budgets page states MCP tools are function tools: "Every function tool call counts, including MCP tools".)

---

## 2. Spend (`harness_spend.md`)

**1. What it is.** "Track what an agent costs, and stop it when a budget is gone." `SpendLimits` "adds each response's price to every configured window and refuses the next request once a window is spent." Positioned against core `UsageLimits`, which "caps tokens, requests and cost for a single `run()`. It does not cover a period longer than one run, a per-tenant share of an allowance, or a counter shared by several workers".

**2. Where.** `pydantic_ai_harness` (`SpendLimits`), `pydantic_ai_harness.spend_limits` (`Budget`, stores, events, exceptions). Pip extra: not stated; Redis store "adds no dependency" (protocol `RedisClient`: `hgetall` and `eval`); Postgres store takes "driver-neutral `PostgresPool` protocol" and you "Install the driver yourself" (`pip install asyncpg`). No extra model calls. Prices from the `genai-prices` package.

**3. Key API.**
- `SpendLimits(budgets=(), store=InMemorySpendStore(), price=None, on_spend=None (deprecated), on_unpriced='zero' | 'raise', expose_tools=False, clock=utc_now)`
- `Budget(usd=None, tokens=None, window='day', scope=None, warn_at=None, name='default', retain='window default')`; `window` is one of `run`, `conversation`, `day` (default), `month`, `total`; `usd`/`tokens` are "a value or a callable resolving one from the run"; `scope: Callable[[RunContext], str] | None`.
- Stores: `InMemorySpendStore`, `RedisSpendStore(client, prefix='pydantic-ai-harness:spend', dedup_retain=...)`, `PostgresSpendStore(pool, *, table='spend', dedup_retain=DEFAULT_DEDUP_RETAIN, sweep_every=256)`; custom: any object with `get_many` and `add_many` (`BatchSpendStore`).
- `await limits.status(ctx=None, *, scope=None) -> tuple[BudgetStatus, ...]`; `await limits.exhausted(ctx=None, *, scope=None) -> bool` ("a workflow admission check that needs no `RunContext`"; "It reserves nothing").
- Events/exceptions: `SpendRecordedEvent`, `SpendLimitExceeded` (subclass of `UsageLimitExceeded`), `UnpricedModelError`, `UnpricedModelWarning`.

```python
from decimal import Decimal

from pydantic_ai_harness import SpendLimits
from pydantic_ai_harness.spend_limits import Budget

SpendLimits(
    budgets=[
        Budget(usd=Decimal('5'), window='run'),  # one runaway run
        Budget(usd=Decimal('100'), window='day'),  # the whole deployment, per day
        Budget(usd=Decimal('2000'), window='month', warn_at=0.8),
        Budget(usd=Decimal('10'), window='day', scope=lambda ctx: ctx.deps.tenant_id, name='tenant'),
    ]
)
```

**4. Spec.** Partly. "`Agent.from_spec` supports the part of the configuration a spec can express":
```yaml
- SpendLimits:
    budgets:
      - {usd: '100', window: day}
      - {usd: '2000', window: month, warn_at: 0.8}
    on_unpriced: raise
```
"`store`, `price`, `on_spend`, `clock`, a budget's `scope`, and a callable `usd` or `tokens` take callables or live objects; a spec naming them is rejected, not ignored." `from_spec` signature: `budgets`, `on_unpriced`, `expose_tools`, `id='spend_limits'`, `description`, `defer_loading`. `usd` is "accepted as a string so YAML cannot round a price through a float".

**5. Per-run.** Yes, in Python. `scope` "derives a partition key from the run, so tenants count separately; typed against the agent's `deps`". "A ceiling can come from the run, so each partition gets its own allowance (a customer's plan, an agent's cap, a job's approved budget)": `Budget(usd=lambda ctx: ctx.deps.allowance_usd, window='month', scope=lambda ctx: ctx.deps.id, name='account')`. The ceiling callable is "called with it whenever the budget is read, more than once per request, so keep it to reading what the application loaded before the run." "`None` means no ceiling on that partition." "a resolved zero or less is accepted: nothing is allowed, so the partition reads as exhausted". "The counter key does not include the ceiling, so a partition's spend carries over when its allowance changes." `Budget.scope` doc: "Partitions the counter -- per tenant, per user, per agent."

**6. State.** Counters in a spend store keyed on "`name`, `window`, `scope` and the current period". Default `InMemorySpendStore`: "keeps counters in the process: it catches a runaway loop inside one worker and does nothing for a budget spread across a queue." `RedisSpendStore` and `PostgresSpendStore` "share one counter across workers". "The default store is built per capability, so two `SpendLimits` share a counter only if given the same store object." "State outlives a run on purpose, so `for_run` is not overridden". Windows: `run` key "carries the run id"; `conversation` per conversation; "`run` and `conversation` windows never roll over, but mint a key per run or conversation, so they expire 24 hours and 30 days after their last write; that expiry hands back the ceiling, and a conversation resumed past its horizon starts from zero." Day windows are UTC days ("Past $100 in a UTC day"). Postgres: two tables created on first use, `{table}_counters` and `{table}_dedup`, with `CREATE TABLE IF NOT EXISTS` under `pg_advisory_xact_lock`; "There are no migrations"; amounts are "integer billionths in a `BIGINT`"; write sets `READ COMMITTED` itself.

**7. Interactions.**
- Durable: "`SpendLimits` supports Pydantic AI durability capabilities. Its clock read, counter read, and accrual are separate durable operations". "`InMemorySpendStore` loses its counters and deduplication markers with its worker, so durable workflows that can recover on another worker need a shared store." Dedup token "combines the run id and step with a digest of replay-stable response content, usage, and provider identity"; it works for out-of-journal recovery "only if the original run and its recovery pass the same `run_id` to `Agent.run`". Markers held for `dedup_retain` ("one hour by default"). "`price` and each budget's `scope` and ceiling callables must be deterministic for the same response and run context."
- Deferred tools: "The pause holds a coroutine, so it lasts only as long as the process. To pause across processes, gate at a tool call: deferred tool calls end the run with a serializable approval request that a later run resumes. Or stop the run and resume it from its message history".
- Fallback: "A response a `FallbackModel` rejected with a `fallback_on` response handler was billed too. Each one in `ModelResponse.failed_attempts` is accrued as its own request". "`Spent.requests` counts these attempts; core's `RunUsage.requests` counts only responses the agent acted on."
- Sub-agents: not stated.
- Telemetry: "A refusal emits a `spend budget exhausted` span with `spend.budget` and `spend.window`. Accrual emits nothing". "`spend.scope` is attached only when `RunContext.trace_include_content` is set, since a scope is usually a tenant or user id and traces have a wider audience than the application."
- `defer_loading=True` is refused.
- `expose_tools=True` "gives the agent a `get_spend` tool. It is off by default".

**8. Limits and warnings (verbatim).**
- "It does not keep spend under the ceiling: the request that crosses the line completes, and concurrent runs can each pass the check before any records anything."
- "A stream stopped part-way is charged for the usage reported so far, which can fall short of the bill… Reconcile against the provider's numbers for exact totals."
- Redis/Postgres: "A read and the increment that follows it are separate round trips, so concurrent runs can each observe a budget as unexhausted and push past it together."
- "Store errors are not swallowed. A read error refuses the request, the safe direction. A write error propagates out of the run after the model has answered and been charged".
- "A write that errors has an unknown outcome, not an untried one… Nothing retries it."
- "Spend events are reports, not approval points: they can follow the response carrying the final answer."
- "A refusal can land mid-run, after tool calls have run and been paid for. Re-running the prompt would repeat them and their side effects"; resume with `capture_run_messages` and `message_history`.
- "Assigning `budgets` skips the constructor's checks… The new ceiling applies to every run sharing this `SpendLimits`, and nothing lowers it again."
- "`UsageLimits` works in-process with no store, and adds input-token limits (cumulative and per request) that `SpendLimits` lacks."
- `on_unpriced='zero'` (default) counts an unpriced response as free and increments `Spent.unpriced_requests`; "If callers choose the model, prefer `'raise'` or supply `price`."

**9. Maturity.** Harness 0.x banner. Deprecated: `on_spend`, `SpendStore` ("the single-key `get` and `add` pair from 0.17.0"), `get`/`add` on bundled stores. Redis key-format migration: "The fallback goes away in 0.28.0". "A rolling deploy under-counts while it lasts"; "A downgrade loses the tagged counter".

### Specific question: spend

- **Measured:** USD (`Spent.usd`, a `Decimal`), total tokens (`Spent.tokens`), model requests (`Spent.requests`), and `unpriced_requests`. Ceilings exist only for `usd` and `tokens`. No time or step/tool-call ceiling on this page.
- **Prices from:** "When `price` is unset or returns `None`, each complete response is priced on its own with genai-prices via `ModelResponse.cost()`". `price` callable "covers a model the registry does not know, such as a local deployment or a negotiated rate".
- **Span:** per run (`window='run'`), per conversation (`'conversation'`), per UTC day, month, or `total`; each optionally partitioned by `scope`. Shared across runs always (state outlives the run); shared across processes only with `RedisSpendStore`, `PostgresSpendStore` or a custom `BatchSpendStore`.
- **At the limit:** "Once a recorded response spends a window, `SpendLimits` refuses the next request" by raising `SpendLimitExceeded` from `before_model_request` ("request is not sent"). `warn_at` only sets `BudgetStatus.warning`; "never blocks".

---

## 3. Ask User (`harness_ask-user.md`)

**1. What it is.** "Let the model ask the user multiple-choice questions mid-run and wait for the answers." "`AskUser` exposes one tool, `ask_user_question`." "The capability owns the question schema and validation; the `answerer` owns the person."

**2. Where.** `pydantic_ai_harness` (`AskUser`), `pydantic_ai_harness.ask_user` (types). Pip extra: not stated. No external service or extra model call. "The capability never prints, reads stdin, or imports a terminal library… There is no default".

**3. Key API.** `AskUser(answerer=..., timeout: float | None = None, id='ask_user')`. Answerer forms: `Answerer` `(request) -> AskUserResponse`; `ContextAnswerer` `(ctx, request)`; `TokenAnswerer` `(ctx, request, token) -> AskUserResponse | None`. Types: `AskUserRequest` (`.questions`, `.id`, `from_tool_call(call)`), `AskUserResponse(answers=..., cancelled=True)`, `AskUserAnswer(header=, selected=(...), custom_answer=, note=)`; helpers `check_response`, `ask_user_result(request, response)`, `TOOL_NAME`. Events `AskUserRequestedEvent`, `AskUserAnsweredEvent`.

```python
from pydantic_ai import Agent
from pydantic_ai_harness import AskUser
from pydantic_ai_harness.ask_user import AskUserAnswer, AskUserRequest, AskUserResponse


async def pick_first(request: AskUserRequest) -> AskUserResponse:
    answers = [AskUserAnswer(header=q.header, selected=(q.options[0].label,)) for q in request.questions]
    return AskUserResponse(answers=tuple(answers))


agent = Agent('anthropic:claude-fable-5-2', capabilities=[AskUser(answerer=pick_first)])
```

**4. Spec.** "A spec can set `answerer`, and with it `timeout`, only to `null`, which pauses the run… an answerer is a live object a spec has no way to name". `from_spec(*, answerer: None, timeout: None = None, id='ask_user', description=None, defer_loading=False)`.

**5. Per-run.** An answerer with two required positional parameters receives `(ctx, request)`: "`ctx.deps`, `ctx.model`, and `ctx.messages` belong to the run that called the tool. For a delegated agent, that is the child's run, not the parent's." "To serve several UIs, pass one answerer that dispatches to them." "Durable execution can restrict access to context fields".

**6. State.** None of its own described. With `answerer=None`: "Keep the paused run's `all_messages()` and its pending questions wherever you keep sessions". Token waits follow `HandleDeferredToolCalls` rules (in process, or recorded by a supporting engine).

**7. Interactions.**
- Built on deferred tools: "Each question is a deferred tool call marked as a question: the tool raises `CallDeferred(kind='question')`, so `DeferredToolRequests.kind()` reports `'question'` for it. `AskUser` then answers its own questions in its `handle_deferred_tool_calls` hook, one at a time, by calling the answerer through `wait_for_external_event`".
- Ordering: "`AskUser` answers its questions before a `HandleDeferredToolCalls` handler is asked about what's left, wherever you list them, and its answer passes the tool's `after_tool_execute` hooks, such as result guards".
- Durable: plain run = in process; AWS Lambda durable functions and Temporal record the answerer's response; "On DBOS, Prefect and other durable engines without support for waiting, the engine refuses the wait with a `UserError`." Temporal: "`AskUserRequestedEvent` isn't emitted; `AskUserAnsweredEvent` is" (#7971).
- Telemetry: "`AskUser` emits no spans. Core's tool-call span records the questions as the tool's arguments". Answers "appear in the following model request's tool result and user content"; "Set `include_content=False` to leave them out."
- "Because the question is a deferred call, it waits until the other tool calls from the same model response have finished."

**8. Limits and warnings (verbatim).**
- "The model writes the questions, and a prompt injection can make it ask for a password or a token. Present the questions as coming from the model, not as a system or sign-in prompt."
- Schema limits: 1 to 10 questions per call; `header` 1 to 25 characters; `question` 1 to 500; 2 to 6 options; `label` 1 to 50; `description` at most 200. Control and format characters are rejected. Multiple-choice only: "Whether to offer text entry is up to the answerer; the model cannot request it."
- Custom text: "Its length is not limited, so cap free text that arrives from a client before returning it."
- "`timeout` needs an answerer to bound, so combining it with `answerer=None` raises `UserError`."
- "A run cancelled while the answerer waits emits no answered event, so also clear waiting state when the run ends."
- One per agent: default `id` `'ask_user'`; two that differ raise `UserError`.

**9. Maturity.** Harness 0.x banner. Open issue #7971 referenced. "The tool schema mirrors Code Puppy's `ask_user_question`".

### Specific question: Ask User

- **How the model asks:** it calls the `ask_user_question` tool with "one to ten questions, each with a short `header`, the question text, two to six options (a `label` and an optional `description`), and `multi_select`". The capability validates, hands the `AskUserRequest` to your `answerer`, "and returns the picked labels keyed by header. If the user declines, the model is told so and the run continues."
- **Answer arriving later in another process, two routes:**
  1. `answerer=None`: "every `ask_user_question` call is deferred instead: the run ends with `DeferredToolRequests` output, so your `output_type` must include it, and you answer in a later run, from the same process or another one." Rebuild with `AskUserRequest.from_tool_call(call)`, render with `ask_user_result(request, response)`, pass in `DeferredToolResults.calls`, and call `agent.run(message_history=messages, deferred_tool_results=...)`.
  2. `TokenAnswerer` `(ctx, request, token)`: "hand the token on, for example in a Slack message, and return `None`. The answer then arrives when your code resolves the token with the JSON form of an `AskUserResponse`: with `resolve_external_event` from `pydantic_ai.external_events` in process, or through the engine's API, such as `resolve_external_event(client, token, payload)` from `pydantic_ai.durable_exec.temporal` or AWS Lambda's `SendDurableExecutionCallbackSuccess`." Cross-process only on Temporal or AWS Lambda; in a plain process the resolver must run "in process".
- **Built on deferred tools?** Yes (quote in field 7).

---

## 4. Handle Deferred Tool Calls (`capabilities_handle-deferred-tool-calls.md`)

**1. What it is.** "`HandleDeferredToolCalls` is a capability that adds no tool for the model. It resolves the deferred tool calls that other tools raise: tools that require approval, external tools and `CallDeferred` calls, and the questions Pydantic AI Harness's `AskUser` asks with `answerer=None`."

**2. Where.** Core: `from pydantic_ai.capabilities import HandleDeferredToolCalls`; `pydantic_ai.external_events` (`wait_for_external_event`, `resolve_external_event`, `fail_external_event`); `pydantic_ai.durable_exec.temporal` (`TemporalDurability`, `resolve_external_event(client, token, answer)`, `fail_external_event`, `PydanticAIPlugin`); AWS Lambda durability is in Harness (`pydantic_ai_harness.aws_lambda`: `AWSLambdaDurability`, `durable_agent_handler`). Pip extra: not stated. No extra model call.

**3. Key API.** `HandleDeferredToolCalls(handler, timeout=timedelta(...), name='deferred_tool_calls')`. `requests.approvals`, `requests.calls`, `requests.validated_args[tool_call_id]`, `requests.kind(tool_call_id)` (`'approval'`, `'question'`, `'external'`), `requests.build_results(approve_all=True)` / `build_results(approvals={...}, answered_by={...})`. Answer type `DeferredToolResults(approvals=, calls=, metadata=, answered_by=)`; approval values `True`, `False`, `ToolDenied(message)`, `ToolApproved(override_args=...)`; call results any JSON value, `ToolFailed`, `ModelRetry`.

```python
from pydantic_ai import Agent, RunContext
from pydantic_ai.capabilities import HandleDeferredToolCalls
from pydantic_ai.tools import DeferredToolRequests, DeferredToolResults


async def handle_deferred(ctx: RunContext, requests: DeferredToolRequests) -> DeferredToolResults:
    return requests.build_results(approve_all=True)  # (1)


agent = Agent('openai:gpt-6.1-sol', capabilities=[HandleDeferredToolCalls(handle_deferred)])
```

**4. Spec.** Not stated. The handler is a Python callable.

**5. Per-run.** Handler receives `ctx: RunContext` and the pending requests, so it can decide from `ctx.deps` and `requests.validated_args` ("Real handlers typically inspect `requests.approvals` and `requests.calls` and decide per call: check a policy, ask an operator, or execute an external call."). On Temporal the handler "gets the run's own context, so `ctx.deps` doesn't have to be serializable."

**6. State.** No store of its own. A token wait lives "in the process" (plain run) or in the durable engine's history (Temporal workflow history; Lambda callback). Pending approvals are yours to store: "A real app keeps them in a database, so an admin UI can list them."

**7. Interactions.**
- Composition: "Several deferred tool call handlers can share an agent. Each gets the calls the ones before it left pending." "A handler that takes a token orders itself innermost, so it is only asked about what every other handler left pending, wherever it is listed." Those others include an auto-approving `HandleDeferredToolCalls`, `ApprovalReviewer`, `AskUser`.
- Partial answers: "An answer doesn't have to cover every pending call. The calls it leaves out stay pending, and the run ends with them as its `DeferredToolRequests` output. That fails the run unless `DeferredToolRequests` is in the agent's `output_type`."
- Telemetry: "`HandleDeferredToolCalls` emits no telemetry of its own. The run's `DeferredToolRequestsEvent` and `DeferredToolResultsEvent` mark the handler in the event stream, and a durable engine's execution history shows a wait." "`answered_by` is reported in the run's `DeferredToolResultsEvent`. Pydantic AI does not check it."
- Sub-agents: not stated.
- Durable handler behaviour: two-parameter form "isn't recorded: when the engine replays the run, the handler runs again"; token form "runs once, inside a durable unit that records its answer and isn't run again on replay. The engine can retry it when it fails, so make it return quickly and keep it idempotent, for example by keying the message or database row on the token."

**8. Limits and warnings (verbatim).**
- "`run_stream()` ends the run on a call to a tool declared with `requires_approval=True` or as external without running deferred tool call handlers (#12686). For those tools, use `run()`, `iter()` or `run_stream_events()`."
- "The wait lives in the process: if the process restarts, the run and its wait are gone, and resolving the old token raises a `UserError`. So does a token that is wrong, from another process, or already resolved, timed out or cancelled."
- "Whoever can resolve the token decides the calls. That includes their arguments, through `override_args`, the `metadata` tools read, and the `answered_by` the run reports. So a tool must not treat `metadata` or `answered_by` as proof of who approved. Pydantic AI checks only the answer's shape and that it names pending calls. In process and on AWS Lambda, treat the token as a bearer credential. On Temporal, the token is in the workflow history, so the boundary is permission to signal the workflow… Either way, authorize the approver in the code that resolves it."
- An invalid token answer, or one naming a non-pending call, "fails the run with a `UserError`".
- "`wait_for_external_event`… Don't call it from a tool that runs in a durable unit… it raises a `UserError` there."
- Temporal: import the agent under `workflow.unsafe.imports_passed_through()`, otherwise "the handler is the sandbox's copy".

**9. Maturity.** Core (no 0.x banner on this page). "`RequestInput` is deprecated… keeps working, with a deprecation warning, until the next major version." Open issue #12686. DBOS/Prefect "Not supported yet".

### Specific question: HandleDeferredToolCalls

- **Ending the run vs handling inside the run:** "Without it, the run ends with `DeferredToolRequests` output. With it, your handler resolves the calls and the same run continues: approved calls execute, denied ones are reported to the model, and external results and answers are filled in." And: "Ending the run with `DeferredToolRequests` output and starting a new run with the answer, as Deferred Tools shows, remains an option when the run can't stay open while it waits and has no durable engine to keep it." "For waits that must survive restarts, use a durable engine, or end the run with `DeferredToolRequests` output and store the conversation as Pausing a conversation shows."
- **Handler signatures:**
  - "**`handler(ctx, requests)` answers in place.** It returns `DeferredToolResults` with results for some or all pending calls, or `None` to decline… It can be sync or async."
  - "**`handler(ctx, requests, token)` can also hand a resume token on.** A third required positional parameter selects this form. The handler answers in place the same way, or hands the token to whoever will answer and returns `None`. The run then waits until the token is resolved with the answer."
  - "A token handler that wants to leave every call to later handlers returns empty results, `requests.build_results()`. Returning `None` would make the run wait for the token."
  - "Use the first form when the handler decides without waiting on anything outside the process… Use the second form when the decision comes from outside, such as a person, or when a durable engine should record the answer."
- **Engines section:**
  | Where the run executes | How it waits |
  |---|---|
  | A plain process | "In the process; resolve the token with `resolve_external_event`" |
  | Temporal | "A workflow condition; resolve the token with `resolve_external_event` from `pydantic_ai.durable_exec.temporal`, which signals the workflow" |
  | AWS Lambda durable functions | "A Lambda callback; resolve it with `SendDurableExecutionCallbackSuccess`" |
  | DBOS, Prefect, and other durable engines | "Not supported yet: the engine refuses the wait, so a call that needs an answer fails the run with a `UserError`. Use a handler without a token, or end the run with `DeferredToolRequests` output instead" |
  "A handler without a token is called the same way everywhere." Reason for refusing: "the wait has to be recorded… the person would be asked a second time and could answer differently than the answer the run already acted on."
- **`timeout`:** "`timeout` and `name` configure the wait, so they need a handler that takes a token. Passing them with a handler that doesn't raises a `UserError`." "`timeout` bounds the wait. The wait can end without an answer in two ways: the timeout elapses, or the token is resolved with a failure. Either way, every pending approval is denied and every pending external call fails, with the message `No decision on this tool call arrived: <reason>`. The run then continues, so the model can tell the user what happened. In process, the timeout also bounds the handler: an async handler still running when it elapses is cancelled. Without a `timeout`, an in-process wait has no limit, and a durable one lasts as long as the engine allows, which on Temporal is the workflow's execution timeout and on AWS Lambda the execution timeout." Page examples use `timedelta(hours=1)` and `timedelta(days=1)`.
- **Waiting for an external event such as a chat button click:** Yes, with the token form. "**Hand the token on**: deliver the question and the token to where a person will see it and return `None`. That could be a Slack message with Approve and Deny buttons, an email with a link, or a row in a database table an admin UI lists. The answer comes back separately, through code you write elsewhere, such as the webhook behind the buttons, which resolves the token with it". Without a durable engine: "call `resolve_external_event(token, answer)` in the process the run is waiting in" (or `fail_external_event(token, reason)`). On Temporal: `resolve_external_event(client, token, answer)`; "The workflow records the answer and waits without holding a worker, for as long as the timeout allows." On AWS Lambda: `SendDurableExecutionCallbackSuccess` / `…Failure`. The primitive is `wait_for_external_event('name', ask=..., timeout=...)`, usable "in or outside an agent run".

---

## 5. Deny Unanswered (`harness_deny-unanswered.md`)

**1. What it is / what it does.** "`DenyUnanswered` denies approval-required calls and unanswered `AskUser` questions with readable results, so a run nobody attends finishes instead of pausing on `DeferredToolRequests`." "A held approval is denied with `message` (`ToolDenied`)." "A deferred `AskUser` question… is answered with `question_message`, which says nobody is available to answer rather than that the user declined." "Any other deferred call stays deferred for its own handler."

**2. Where.** `pydantic_ai_harness` (`from pydantic_ai_harness import AskUser, DenyUnanswered`). Pip extra: not stated. No model call or service.

**3. Key API.** `DenyUnanswered(message=DEFAULT_MESSAGE, question_message=DEFAULT_QUESTION_MESSAGE)`. Defaults: `'No one was available to approve it, so it did not run.'` and `'No one is available to answer in this run; continue without the answer.'`

```python
from pydantic_ai import Agent
from pydantic_ai_harness import AskUser, DenyUnanswered

agent = Agent(
    'anthropic:claude-sonnet-5-5',
    capabilities=[
        AskUser(answerer=None),  # no answerer: every question is deferred
        DenyUnanswered(),
    ],
)
```

**4. Spec.** Not stated.

**5. Per-run.** Not stated (two static strings; no deps-based switch described).

**6. State.** None described.

**7. Interactions.** Ordering: "The handler runs innermost, after every handler that may ask the user, so a present human still wins." (`get_ordering`: "After every handler that may ask the user, including any `HandleDeferredToolCalls` subclass.") Sub-agents: "`SubAgents` delegations and `DynamicWorkflow` child runs carry the parent run's `DenyUnanswered` into the child's capabilities when it is present". Not forwarded to "a named sub-agent under `TemporalDurability`, and a remote sub-agent that a `SubAgentWorker` runs for `TaskControl(remote_agents=...)`". Telemetry: "Emits nothing into telemetry."

**8. Limits.** "This forwarding is specific to `DenyUnanswered` for now: a general way for capabilities to pass themselves on to child runs is being designed in #13135 and will replace it."

**9. Maturity.** Harness 0.x banner; open design issue #13135.

---

## 6. Approval Reviewer (`harness_approval-reviewer.md`)

**1. What it is.** "Let a second model approve the low-risk tool calls that need approval, and leave the rest to a person." "The reviewer can only take a question off the person's plate. It never denies a call, never runs one itself, and does nothing for calls that do not need approval."

**2. Where.** `pydantic_ai_harness.approval_reviewer` (0.x). Install: `pip install pydantic-ai-harness "pydantic-ai-slim[anthropic]"` (provider extra for the reviewer model). Needs one extra model call per reviewed call; the call's arguments go to that model's provider.

**3. Key API.** `ApprovalReviewer(model, *, question: str, tools: ToolSelector = 'all', include_conversation: bool = False, conversation_window: int = 4000, on_review=None, id=None)`. `tools` forms: `'all'`, name list, metadata match such as `{'risk': 'low'}`, predicate `lambda ctx, tool_def: ...`. `ApprovalReview(tool_name, tool_call_id, decision: 'approve' | 'ask', answer, confidence)`.

```python
from pydantic_ai import Agent, DeferredToolRequests
from pydantic_ai_harness.approval_reviewer import ApprovalReviewer

reviewer = ApprovalReviewer(
    'anthropic:claude-haiku-5-5',
    tools=['run_shell'],
    question='Could this destroy data, spend money, or leak secrets?',
)
agent = Agent(
    'anthropic:claude-fable-5-2',
    capabilities=[reviewer],
    output_type=[str, DeferredToolRequests],
)
```

**4. Spec.** Yes: "`ApprovalReviewer` publishes an agent-spec schema for a string model identifier, the question, the serializable `tools` forms (`'all'`, a name list, a metadata match), `include_conversation`, `conversation_window`, and the standard capability fields. A live `Model`, a predicate selector, and the `on_review` callback are code-only."

**5. Per-run.** Only through the predicate form of `tools` (`lambda ctx, tool_def: ...`, code-only). Model and question are fixed per instance. Otherwise not stated.

**6. State.** None described. "A call the person decides is not reviewed again."

**7. Interactions.**
- Hook: `handle_deferred_tool_calls`. "Only calls that need approval reach the reviewer": tool registered with `requires_approval=True` or raising `ApprovalRequired`, "which includes a `ToolGuardrail` that returns `GuardrailResult.approve()` and a `ToolCallJudge` with `on_uncertain='ask'`". "Externally executed calls (`CallDeferred`) are not approval requests, so they are left alone too."
- Ordering: "If the agent has a `HandleDeferredToolCalls` handler, the handler receives only the requests the reviewer left; the reviewer is ordered ahead of it whichever order you list them in. That includes a handler that takes a resume token". Otherwise the left-over requests "end the run as `DeferredToolRequests` output".
- Usage: "Each review's model usage is added to the outer run's usage and respects its usage limits… A review the budget cannot fit is not made, and the call is left for the person." Calls in a batch "are reviewed one at a time".
- Durable: "each review is a durable operation… checkpointed under the name `<agent>__capability__<id>.review`"; needs an explicit `id`; `on_review` runs again on replay.
- Telemetry: `review tool approval` span with `approval_reviewer.tool`, `.tool_call_id`, `.model_result`, `.decision`, `.confidence`, `.error.type`, `.arguments` ("only when `trace_include_content` is on"). "The internal reviewer agent is not instrumented, so its prompt (which contains the call's arguments) is not recorded even when global instrumentation is on."
- Sub-agents: not stated.

**8. Limits and warnings (verbatim).**
- "An approval a model gives is a model's decision, on input the agent partly controls. `ApprovalReviewer` is a filter that decides which requests a person no longer sees, not a security boundary. Keep authentication, authorization, argument validation, least privilege, sandboxing, and recovery controls inside or below any tool that destroys data, spends money, exposes secrets, or cannot be undone".
- `include_conversation=True`: "Turning it on widens the reviewer's own prompt-injection surface, because the transcript includes third-party content, and a reviewer that is talked into answering `no` approves the call… That reduces the risk rather than removing it."
- "what the reviewer is shown leaves the process: a call's arguments go to the reviewing model's provider, including for calls the reviewer then leaves for the person."
- "`'all'` also covers the requests a `ToolGuardrail` or a `ToolCallJudge` raises and any approval-required tool added later, all answered by the one `question`, so name the tools the question was written for."
- "An exception raised by `on_review` is not caught: it ends the run, and approvals already made in the same batch are not applied."
- No severity scale: "a model's self-reported severity is not calibrated across models, prompts, or days".

**9. Maturity.** Harness 0.x banner.

### Specific question: Approval Reviewer
- **Model call added:** "one review is a fresh internal-agent run whose entire input is: the fixed reviewer instructions, including your `question`" and "a `<tool_call>` block with the tool name and the call's arguments as JSON". One per selected approval-requiring call. Optional `<conversation>` block clamped to `conversation_window` tokens.
- **Decisions:** model returns "only the literal `yes`, `no`, or `unsure`". `no` = "the call is approved and runs in the same run step"; `yes` and `unsure` = "the call is left for the person". `ApprovalReview.decision` is `'approve'` or `'ask'`. It cannot deny.
- **On failure:** "the model raised, failed validation, or the run's usage limits could not fit the review" = "the call is left for the person". "There is no setting for the failure case… a reviewer that is down, overloaded, or out of budget makes the run ask, and never makes it approve."
- **Warning:** "a filter, not a security boundary" (full quote above).

---

## 7. Tool Call Judge (`harness_tool-call-judge.md`)

**1. What it is.** "Ask a second model whether a tool call may run, and stop it before the tool function executes." "A `yes` blocks the call, a `no` lets it run, and `unsure` follows `on_uncertain`."

**2. Where.** `pydantic_ai_harness.tool_call_judge` (0.x). Install: `pip install pydantic-ai-harness "pydantic-ai-slim[anthropic]"`. One extra model request per selected tool call; arguments go to that model's provider.

**3. Key API.** `ToolCallJudge(model, *, question: str, tools: ToolSelector = 'all', include_conversation=False, conversation_window=4000, on_uncertain: 'block' | 'allow' | 'ask' = 'block', denial_message=..., on_verdict=None, id=None)`. `ToolCallVerdict(tool_name, tool_call_id, verdict: 'allow' | 'block' | 'ask', answer, confidence)`.

```python
from pydantic_ai import Agent
from pydantic_ai_harness.tool_call_judge import ToolCallJudge

judge = ToolCallJudge(
    'anthropic:claude-haiku-5-5',
    tools=['delete_file'],
    question='Would running this destroy data, spend money, or leak secrets?',
)
agent = Agent('anthropic:claude-fable-5-2', capabilities=[judge])
```

**4. Spec.** Yes: "publishes an agent-spec schema for a string model identifier, the question, the serializable `tools` forms (`'all'`, a name list, a metadata match), `include_conversation`, `conversation_window`, `on_uncertain`, `denial_message`, and the standard capability fields. A live `Model`, a predicate selector, and the `on_verdict` callback are code-only."

**5. Per-run.** Only via predicate `tools` selector (`lambda ctx, tool_def: ...`, code-only). Tiering by several judges, each with "its own selector, question, model, and uncertainty policy, and a call must clear all of them". Otherwise not stated.

**6. State.** None described. "A blocked call's `ToolReturnPart` carries the answer, the confidence, and the question under a `tool_call_judge` key in its `metadata`, which the application can read and the model cannot see."

**7. Interactions.**
- Hook: `before_tool_execute`; "runs after the arguments are validated and before the tool function does".
- With `requires_approval=True`: "The call's arguments are validated and the call is deferred, before any execution hook runs. The judge does not see it and is not billed for it." After a person approves, "the judge is asked then". "So the judge is the second gate, not the first, and the effective rule is that both must allow. The judge can still block a call a person approved; it can never release one a person denied". "on an approved call an `on_uncertain='ask'` policy allows it rather than raising a second approval request."
- `on_uncertain='ask'`: "the call reaches the caller in the run's `DeferredToolRequests` output. Include `DeferredToolRequests` in the agent's output type when you use it."
- Composition: "Judges evaluate in capability order and the first block wins". Usage: "Each judge's model usage is added to the outer run's usage and respects its usage limits… A judgement the budget cannot fit is not made, and `on_uncertain` decides the call."
- Durable: "the judgement is a durable operation. It is checkpointed under the name `<agent>__capability__<id>.judge`"; explicit `id` required; `on_verdict` runs again on replay.
- Telemetry: `judge tool call` span with `tool_call_judge.tool`, `.tool_call_id`, `.model_result`, `.verdict`, `.confidence`, `.error.type`, `.arguments` (only with `trace_include_content`). "The internal judge agent is not instrumented".
- "Native tools that the provider executes server-side (hosted web search, code execution) never transit the client, so they are not judged."
- Sub-agents: not stated.

**8. Limits and warnings (verbatim).**
- "`ToolCallJudge` is a filter, not a security boundary: the decision is a model's, on input the agent partly controls. Keep authentication, authorization, argument validation, least privilege, and recovery controls inside or below any tool that destroys data, spends money, exposes secrets, or cannot be undone."
- "The whole validated argument dict goes to the judging model's provider before the verdict comes back, so a call is disclosed even when it is then blocked. Where a tool's arguments can carry credentials or customer data, scope `tools` away from it, or route the judge to a provider you already trust with that data."
- `include_conversation=True`: "widens the judge's own prompt-injection surface, because that transcript includes third-party content… That reduces the risk but does not remove it".
- "Judging adds a model request in the path of every selected tool call, before the tool runs."
- "It has no severity scale and no per-tool thresholds, deliberately".

**9. Maturity.** Harness 0.x banner.

### Specific question: Tool Call Judge
- **Model call added:** "one judgement is a fresh internal-agent run whose entire input is: the fixed judge instructions, including your `question`" and "a `<tool_call>` block with the tool name and its validated arguments as JSON". "The outer agent's conversation, instructions, and tool results are not forwarded."
- **Decisions:** model answers `yes` / `no` / `unsure`; effective verdict `allow`, `block` or `ask`. "A blocked call is not an error. The model receives `denial_message` in place of the tool's result and carries on".
- **Default on failure:** `on_uncertain` "covers every case where the judge did not produce a usable `yes` or `no`: the model answered `unsure`, it raised, it exceeded the run's usage limits, or its output failed validation." Default `'block'`: "because a judge that is down or overloaded should not be a way to get a call through."
- **Warning:** "a filter, not a security boundary" (full quote above).

---

## 8. Prompt Injection Defender (`harness_prompt-injection-defender.md`)

**1. What it is.** "`PromptInjectionDefender` checks normally returned local tool results for indirect prompt injection using defender by StackOne. Use it when tools return untrusted text such as emails, tickets, documents, or web content." "Results pass through unchanged by default. Set `block_high_risk=True` to replace a result that the built-in defense rejects with a short notice."

**2. Where.** `pydantic_ai_harness` (0.x). Extras: `pip install "pydantic-ai-harness[prompt-injection-defender]"` (pattern detection) and `"pydantic-ai-harness[prompt-injection-defender-ml]"` (local ML classifier, ONNX Runtime). "The capability requires Python 3.11 or newer." Third-party library `stackone_defender` (StackOne `defender-py`). No extra LLM call and no external service stated: semantic detection is "local ML classification".

**3. Key API.** `PromptInjectionDefender(defense=None, *, block_high_risk: bool | None = None, semantic_detection: bool = False, tool_filter: ToolSelector = 'all', on_detection=None, blocked_message=..., id=None)`. `on_detection(ctx: RunContext, call: ToolCallPart, verdict: DefenseResult)`. Custom: `stackone_defender.create_prompt_defense(block_high_risk=True, tier2_fields=['subject', 'body'])`.

```python
from pydantic_ai import Agent
from pydantic_ai_harness import PromptInjectionDefender

agent = Agent(
    capabilities=[PromptInjectionDefender(block_high_risk=True)],
)
```

**4. Spec.** Yes: `from_spec(defense: None = None, *, id, description, defer_loading, block_high_risk, semantic_detection, tool_filter: SerializableToolSelector = 'all', on_detection: None = None, blocked_message)`. "Build from an agent spec, where `defense` and `on_detection` can only be `None`."

**5. Per-run.** `tool_filter` accepts "all tools, selected tool names, or tools accepted by a `ToolSelector`"; `on_detection` receives `ctx`. Per-tenant thresholds: not stated (thresholds live on the `PromptDefense` object).

**6. State.** None across runs described. The ML model "is preloaded at run start" (`before_run`). A rejected result's replacement `ToolReturn` "carries a diagnostic summary in metadata under `prompt_injection`. Metadata is available to the application and is not sent to the model."

**7. Interactions.**
- Hook: `after_tool_execute`; ordering: "Classify closest to tool execution, before other capabilities reshape the result."
- Deferred: "Provider-native tools and externally supplied deferred results are not classified."
- Durable: "classification with `semantic_detection=True` or a supplied `defense` runs as a durable operation, as does the semantic warmup, because the ML classifier can't load in workflow code. A replay reuses the recorded verdict. `on_detection` and the span run from the hook, so a replay repeats them." Needs explicit `id` on a durable-capable agent.
- Telemetry: "each flagged verdict emits a zero-duration `prompt_injection flagged` span, with or without `on_detection` and `block_high_risk`", with `gen_ai.tool.name`, `gen_ai.tool.call.id`, `prompt_injection.action` (`blocked` or `reported`), `.risk_level`, `.detections`, `.tier2_score`, `.fields_sanitized` ("only when the instrumentation includes content"). "The tool result text is not recorded. Clean results emit no span."
- Sub-agents: not stated.

**8. Limits and warnings (verbatim, "Scope and limitations").**
- "The capability classifies results from normally completed client-executed tools. Provider-native tools and externally supplied deferred results are not classified. Tool retry and failure messages raised with `ModelRetry` or `ToolFailed` are also outside its scope."
- "`ToolReturn.metadata` and metadata on additional content items are not [classified]. A rejected result drops the original value, content, and metadata."
- "The default pattern detector checks common text fields. Bare string results and strings in `ToolReturn.content` are treated as content fields. Other strings not under recognized text fields require `semantic_detection=True`. Strings used as mapping keys are not classified, even with `semantic_detection=True`."
- "Referenced media is not fetched or decoded, so instructions inside images, audio, video, or documents are not inspected."
- "An exception from the callback fails the run."
- "On Python 3.15 that extra installs pattern detection only, until ONNX Runtime publishes Python 3.15 wheels."

**9. Maturity.** Harness 0.x banner; depends on a third-party package; Python 3.15 gap.

### Specific question: Prompt Injection Defender
- **How it works:** classifies each locally executed tool result with `stackone-defender` after the tool returns. Tier 1: "pattern detection over recognized text fields, bare string results, and `ToolReturn` content". Optional Tier 2: "local ML classification beyond known patterns" (`semantic_detection=True`, ML extra). The page mentions "Tier 3" only as something a custom `defense` can configure. No LLM call is described.
- **Claims:** "Indirect prompt injection is instructions planted in third-party data, such as emails, tickets, documents, and MCP payloads, that redirect the agent." "With `block_high_risk=True`, the built-in defense rejects detected high or critical risk results, which are replaced with `blocked_message` so their content never reaches the model."
- **Disclaims:** default is report-only ("`None` keeps the library default (`False`: report only)"); the scope list above. No detection-rate or guarantee claim is made on the page.

---

## 9. Tool Budgets (`harness_tool-budgets.md`)

**1. What it is.** "Cap how many times the model can call each tool, or any tool, in one run, and refuse a call that repeats an earlier one exactly. An over-budget or repeated call is answered with a tool result that tells the model what it hit, and the run continues."

**2. Where.** `pydantic_ai_harness` (0.x); `pip install pydantic-ai-harness`. No model call or service.

**3. Key API.** `ToolBudgets(per_tool: Mapping[str, int] = {}, total: int | None = None, refuse_repeats: AbstractSet[str] = frozenset())`. `ToolBudgetReason = Literal['repeat', 'per_tool', 'total']`.

```python
from pydantic_ai import Agent
from pydantic_ai_harness import ToolBudgets

budgets = ToolBudgets(per_tool={'web_search': 3}, total=20, refuse_repeats={'web_search'})
agent = Agent('anthropic:claude-opus-5-5', capabilities=[budgets])
```

**4. Spec.** Not stated.

**5. Per-run.** Not stated. Fields are static values; no callable or deps form shown.

**6. State.** "Counts live in the instance `for_run` creates for each run, not in message history, so compaction that summarizes earlier calls away doesn't hand a budget back". One run only: "A run that continues an earlier conversation through `message_history` starts at zero. So does a run resumed after a tool approval or other deferred call resolved outside the run, rather than by a handler inside it: with approval rounds, `per_tool={'web_search': 3}` allows three calls per round, not per task." Nothing shared across processes.

**7. Interactions.** Hook `wrap_tool_execute`. Deferred: "A call counts once its execution starts, whether the tool then returns, raises `ModelRetry`, fails, or raises `CallDeferred`… A call that another capability skips or holds for approval, such as a Tool Call Judge block or an approval request, doesn't count. A refused call doesn't count either." MCP: "Every function tool call counts, including MCP tools and tools other capabilities add. Calls the provider runs itself (native tools) and output tools don't." Names: "`per_tool` and `refuse_repeats` use the tool's name as the model sees it, after any prefix." Durable: checks "run again in the same order over the journaled responses and reach the same refusals, so a replay doesn't double-count." Telemetry: "Each refusal emits a zero-duration `tool call refused` span… with `tool_budgets.reason` and `tool_budgets.tool_name`." Sub-agents: not stated.

**8. Limits (verbatim).** "A budget must be at least 1." "`UsageLimits.tool_calls_limit` stays the hard ceiling: it raises `UsageLimitExceeded` and ends the run. A refused call is still a call the model made, so it counts toward that limit." "Repeats are opt-in per tool, because a polling tool repeats its call on purpose." "A call that failed isn't remembered, so it can be made again."

**9. Maturity.** Harness 0.x banner.

**At the limit:** the call does not run; the model gets a tool result such as "3 of 3 `web_search` calls used; no more are allowed in this run." The refusal is a `ToolReturn` with `metadata` `{'origin': 'pydantic-ai-harness.tool_budgets.refusal.v1', 'reason': reason}`; the run continues.

---

## 10. Detect Loops (`harness_detect-loops.md`)

**1. What it is.** "Notice when an agent repeats the same actions without making progress, and interrupt it before the loop uses up the run's request, token, or cost budget." "The capability adds no tools or instructions, so a run without a loop sends the same requests it would without it."

**2. Where.** `pydantic_ai_harness` (`DetectLoops`), `pydantic_ai_harness.detect_loops` (`LoopJudge`, `LoopDetector`, `RepetitionDetector`, `LoopDetectedError`, `DetectedLoop`, `LoopNudgePart`); `pip install pydantic-ai-harness`. No model call by default; optional `LoopJudge(model=...)` adds a small-model call.

**3. Key API.** `DetectLoops(window=10, repeated_call_threshold=5, repeated_result_threshold=3, alternating_calls_threshold=3, repeated_text_threshold=3, stream_detector=RepetitionDetector(), stream_channels=('thinking', 'text', 'tool_args'), stream_check_every=256, repeated_parallel_call_threshold=5, action='nudge' | 'error' | handler)`. `RepetitionDetector(min_period=20, max_period=2000, min_distinct_chars=8, min_repeats=8, min_chars=2000)`. `LoopJudge(model=None, agent=None, heuristic=..., every=None, max_chars=4000, timeout=5.0)`. Handler: `Callable[[RunContext, DetectedLoop], Awaitable[None] | None]`.

```python
from pydantic_ai import Agent
from pydantic_ai_harness import DetectLoops

agent = Agent('anthropic:claude-opus-5-5', capabilities=[DetectLoops()])
```

**4. Spec.** Not stated.

**5. Per-run.** A handler `action` receives `ctx` and a custom `LoopDetector.detect(ctx, sample)` receives `ctx`. Thresholds are fixed per instance; deps-dependent thresholds not stated.

**6. State.** "What a run recorded lives in memory, in the instance `for_run` creates for that run." "Only the current run's responses are recorded. A run that continues an earlier conversation through `message_history` starts with nothing counted." Nothing shared across processes.

**7. Interactions.** Ordering: "`DetectLoops` runs outermost among the agent's capabilities". Durable: hooks "run in workflow code, so when Temporal, DBOS, or Prefect replays a run, they run again in the same order over the journaled responses and reach the same decisions." "the checks within a response run on the whole response, in workflow code, and the stream isn't stopped early. `LoopJudge` never asks its model in workflow code". "`LoopDetectedError` is an `AgentRunError`, so under Temporal it fails the workflow rather than the workflow task." Telemetry: zero-duration `loop detected` span with `detect_loops.pattern`, `.action`, `.count`, `.window`, `.tool_names`, and `.fingerprints` / `.passage` "only when `trace_include_content` is enabled". "Only function tool calls count. Calls the provider runs itself (native tools) are not compared." With `InputGuardrail(parallel=True)`: waits for the guard's verdict. Deferred tools, sub-agents: not stated.

**8. Limits (verbatim).** "A nudge doesn't stop a model that ignores it. Combine it with `UsageLimits` for a hard stop." "`DetectLoops` does not detect a run that keeps exceeding the model's context window, and it doesn't truncate, restart, or roll back the run". Polling: "A tool polled until a job finishes, with arguments that don't change, is a `repeated_call` loop after 5 polls within 10 calls". Default heuristic "doesn't catch a loop that changes a little on each pass". Fingerprints: "a short argument, such as a user id, can be recovered by hashing candidate values." `run_stream()` cannot retry once output has started streaming.

**9. Maturity.** Harness 0.x banner.

**What it limits / at the limit:** eight patterns. Across responses: `repeated_call`, `repeated_result`, `alternating_calls`, `repeated_text`. Within a response: `repeated_thinking`, `repeated_stream_text`, `repeated_tool_args`, `repeated_parallel_call`. `'nudge'` (default) enqueues a `LoopNudgePart` (a mid-conversation system prompt); for an in-response loop it also stops the stream and retries via `ModelRetry`, counting "against the agent's output retries". `'error'` raises `LoopDetectedError`, "which ends the run". A handler decides itself.

---

## 11. Wrap Up At Limits (`harness_wrap-up-at-limits.md`)

**1. What it is.** "End a run with a final answer when a usage limit would otherwise stop it with `UsageLimitExceeded`." It works off the run's core `UsageLimits`.

**2. Where.** `pydantic_ai_harness` (0.x); `pip install pydantic-ai-harness`. No extra model call (it changes the last allowed request).

**3. Key API.** `WrapUpAtLimits(prompt=DEFAULT_WRAP_UP_PROMPT)`; `wrapped_up_by(messages) -> LimitName | None`; `WrapUpPart`; `LimitName = Literal['request_limit', 'tool_calls_limit', 'input_tokens_limit', 'output_tokens_limit', 'total_tokens_limit']`. Default prompt: "This run's budget allows only this one last response, and tools are unavailable. Give your final answer now with what you have, and say what is left unfinished."

```python
from pydantic_ai import Agent
from pydantic_ai.usage import UsageLimits
from pydantic_ai_harness import WrapUpAtLimits

agent = Agent('anthropic:claude-opus-5-5', capabilities=[WrapUpAtLimits()])


async def research(topic: str) -> str:
    result = await agent.run(topic, usage_limits=UsageLimits(request_limit=10, tool_calls_limit=30))
    return result.output
```

**4. Spec.** Not stated.

**5. Per-run.** Limits come from the `usage_limits=` passed to each `agent.run(...)`, so they are per run by construction. The `prompt` is fixed per instance.

**6. State.** "`WrapUpAtLimits` keeps no state of its own: it decides from the run's usage and message history." One run only.

**7. Interactions.** Hook `before_model_request`. Durable: "its hooks run in workflow code, so when Temporal, DBOS or Prefect replays a run, they make the same request the last." Telemetry: zero-duration span `run wrapped up` with `wrap_up_at_limits.limit`; "The span carries no prompt text." Sub-agents: "give a sub-agent its own `SubAgent.usage_limits` and add `WrapUpAtLimits` to its capabilities… A sub-agent that shares the parent's budget (no `usage_limits` of its own) would spend the parent's last request on its answer, so the parent then raises." Compaction: `SummarizingCompaction` "has no request left there and raises `UsageLimitExceeded`". Deferred tools: not stated.

**8. Limits (verbatim).**
- "`cost_limit` and `per_request_input_tokens_limit` aren't projected, and raise as before."
- "A batch of tool calls larger than any before it that would go over `tool_calls_limit` still raises `UsageLimitExceeded`, before any of its calls run."
- "A final request that uses more than projected still raises `UsageLimitExceeded`."
- "If the final answer fails output validation, no request is left for the retry and the run raises `UsageLimitExceeded`."
- "A run given no `usage_limits` gets the default `UsageLimits`, whose `request_limit` is 50, so it wraps up on its 50th request instead of raising."
- "A model that still calls tools on the final request, as a provider that doesn't enforce `tool_choice='none'` allows, has them run as usual".

**9. Maturity.** Harness 0.x banner; open core items #8840, #11846, #11454.

**At the limit:** when limits "leave room for one more model request but not for another after it", it "sets `tool_choice='none'` and keeps the tool definitions" and "adds a request-scoped instruction capability part, a `WrapUpPart`, asking the model to answer now with what it has. The model's answer is the run's output."

---

## 12. Model Router (`harness_model-router.md`)

**1. What it is.** "Choose the model for an agent run from a named menu, using another Pydantic AI model to make the choice."

**2. Where.** `pydantic_ai_harness.model_router` (0.x); `pip install pydantic-ai-harness 'pydantic-ai-slim[openai]'` for the example. Adds a router model request: one per run (`'once'`) or one per logical step (`'per_step'`).

**3. Key API.** `ModelRouter(choices: Mapping[str, ModelChoice], router_model, default: str, mode: 'once' | 'per_step' = 'once', probability_threshold: float | None = None)`; `ModelChoice(model, description)`. Default `id` `'model_router'`.

```python
from pydantic_ai import Agent
from pydantic_ai_harness.model_router import ModelChoice, ModelRouter

router = ModelRouter(
    choices={
        'fast': ModelChoice(
            'openai:gpt-6-luna',
            'Lookups, extraction, or a change confined to one place.',
        ),
        'capable': ModelChoice(
            'openai:gpt-6.1-sol',
            'Architecture, security, or a decision that is expensive to get wrong.',
        ),
    },
    router_model='openai:gpt-6-luna',
    default='capable',
)

agent = Agent(
    instructions='You are a helpful engineering assistant.',
    capabilities=[router],
)
```

**4. Spec.** No: "`ModelRouter` is configured in Python and does not publish an AgentSpec entry. Its choice and router fields can contain live `Model` instances, and the output type depends on the runtime choice keys." (`get_serialization_name`: "Not spec-serializable because choices can hold live `Model` instances.")

**5. Per-run.** Choosing API keys or providers from `deps` is not stated. What the page says: "Both the router and choice models may be model names or configured `Model` instances. Model instances preserve their clients, credentials, base URLs, and instrumentation." The menu is fixed at construction. "A model passed directly to `run(model=...)`, through a run spec, or through `agent.override(model=...)` takes precedence and skips capability routing." The page points to core primitives for custom selection: "`ModelSelectionContext`, `ModelSelector`, the `get_model()` hook, and `SelectModel`".

**6. State.** `for_run`: "Return a run-scoped router with its own selection cache." One run; nothing shared.

**7. Interactions.** Usage: "The router request shares the parent run's `RunUsage` and usage limits, so its tokens, cost, and requests count toward the run limits and totals." Durable: "the router request is a durable operation… replay restores the recorded choice… A failed router request is recorded as the `default` fallback rather than retried". "Register the model of every `ModelChoice` in the durability capability's `models=`". Telemetry: `model_router.select` span with `model_router.choice`, `.probability`, `.fallback_reason` (`none`, `low_probability`, `error`), `.mode`, `.run_step`, `.error.type`; the internal agent is named `model_router`. Composition: "`ModelRouter` takes precedence over the model passed to the `Agent` constructor. When several capabilities contribute a model, Pydantic AI uses the last contribution." Deferred tools, sub-agents: not stated.

**8. Limits and warnings (verbatim).**
- "The router agent is given the run's message history as its own `message_history`… A router on another provider therefore receives the conversation content used to make the decision, including any files in it."
- "That input is not bounded. In `'per_step'` mode each routing request grows with the conversation".
- "Selection also runs before `before_model_request` and `wrap_model_request`, so a capability that gates or rewrites the prompt at either point does not cover the router request. An `InputGuardrail` acts when the parent model request is made, by which time the router has already sent the original prompt to `router_model` and been billed for it, and it is still sent when the guard then blocks the parent call. Keep `router_model` inside the same trust boundary as the models in `choices`, and enforce any policy about content that must never leave that boundary before the run rather than inside it."
- "A router model that reports no probability for its pick keeps its pick… the threshold has no effect on them."
- "Routing reads that history one step behind compaction."

**9. Maturity.** Harness 0.x banner.

**How routing is decided:** an internal agent whose "output has one `choice` field, whose options are the choice keys, and each option carries its description in the output schema". On router error or invalid output, "`ModelRouter` selects `default` and the main run continues. A `UserError` is the exception… Cancellation is not converted into a fallback either." Low probability (below `probability_threshold`, read from `provider_details` probabilities) also falls back to `default`.

---

## 13. Model Fallback (`capabilities_model-fallback.md`)

**1. What it is.** "`ModelFallback` is a capability that attempts other models when the one serving a request fails, or returns a response you reject. It's the way to fall back to other models in an agent; `FallbackModel` remains for direct model requests and standalone models". "The chain is the model selected for the step, followed by the capability's models".

**2. Where.** Core: `from pydantic_ai.capabilities import ModelFallback`. Pip extra: not stated. No extra service; each attempt is another model request.

**3. Key API.** `ModelFallback(*models, fallback_on=(ModelAPIError, ContentFilterError, OutputTokenLimitExceeded), sticky=False)`. `fallback_on` forms: "a tuple of exception types", "an exception handler, `(Exception) -> bool`", "a response handler, `(ModelResponse) -> bool`", or "a sequence mixing any of the above". Results: `result.response.failed_attempts` (`model_name`, `outcome` = `rejected` | `error`, `usage`, `kind`); all fail = `FallbackExceptionGroup`.

```python
from pydantic_ai import Agent
from pydantic_ai.capabilities import ModelFallback

# Try the OpenAI model first, then the Anthropic one.
agent = Agent('openai:gpt-6.1-sol', capabilities=[ModelFallback('anthropic:claude-sonnet-5-5')])
```

**4. Spec.** Yes:
```yaml
model: openai:gpt-6.1-sol
capabilities:
  - ModelFallback:
      models: [anthropic:claude-sonnet-5-5, google:gemini-4-hydrogen]
      fallback_on: [ModelRateLimitError, ModelUnavailableError]
```
"In a spec, `fallback_on` takes the names of `ModelAPIError` and its subclasses…, `ContentFilterError`, `OutputTokenLimitExceeded` and `UnsupportedSettingWarning`… Exception and response handlers can only be passed in Python". "A spec can also set `sticky: true`". "Model names are resolved when they're attempted… so a spec can also list model IDs of your own that a `ResolveModelId` capability resolves, passed to `Agent.from_spec()` or `Agent.from_file()` with `capabilities=`."

**5. Per-run.** Choosing API keys or providers from `deps`: not stated on this page. What it says: the chain "composes with the agent's model, a model passed to `agent.run(model=...)`, and `SelectModel`: whichever model they choose is attempted first." Models can be instances carrying their own provider/key (example: `AnthropicModel('claude-sonnet-5-5', provider=AnthropicProvider(api_key='...'))`). Own model IDs can be resolved by a `ResolveModelId` capability (detail on another page). Instructions and model settings are re-resolved per model with `ctx.model`.

**6. State.** With `sticky=True`: "Every response records the model that served it as `model_id`, and the attempts that failed before it as `failed_attempts`, so this holds for any later run that continues the conversation, in this process or another." State is in message history. Default: "every request step starts the chain from the model selected for it".

**7. Interactions.**
- Usage: "`usage.requests` counts the step once, so `UsageLimits.request_limit` bounds how many steps the agent takes rather than how many models it tried. The tokens and cost of every attempt that produced a response, including rejected ones, are counted in the run's usage and checked against token and cost limits before the next attempt."
- "A run that reaches its `timeout=` stops with `RunTimedOut` wherever it is… the remaining candidates aren't attempted. Likewise, a request that exceeds the run's usage limits raises `UsageLimitExceeded` whatever `fallback_on` says".
- Deadlines: `request_timeout` "bounds each model's attempt as a whole… each model `ModelFallback` tries gets a fresh deadline, and the `ModelRequestTimeout` it raises… moves on to the next model by default." `first_event_timeout` for streamed requests.
- Durable: "each attempt is a durable model operation of its own: on Temporal, an activity per model tried… Temporal's default retry policy retries without limit: set `maximum_attempts`… so that a failing model doesn't hold up the fallback." Handlers in `fallback_on` "run in workflow code… keep them deterministic and free of I/O." "a model instance must be registered with the durability capability's `models`, then given to `ModelFallback` by that name". Engines named: Temporal, DBOS, Prefect, Absurd, pgtask, AWS Lambda, Azure Durable Task, Render Workflows.
- Telemetry: "the model request (`chat`) span is named after the model that answered… Each failed attempt gets its own `model request attempt <model name>` child span with an ERROR status".
- Hooks: "`before_model_request` and `wrap_model_request` run once per step"; `prepare_model_request` "runs again for every attempt". "`ModelFallback` is positioned innermost".
- Deferred tools, sub-agents: not stated.

**8. Limits and warnings (verbatim).**
- "Falling back is not retrying: the next model usually can't use the prompt cache that earlier requests built on the first one, and can answer differently and at a different price."
- "Passing only a response handler as `fallback_on` replaces the default… so API errors, refusals and cut-off responses are no longer fallen back from."
- "Provider SDKs often retry failed requests themselves before raising, which delays falling back. Set `ModelSettings['max_retries']` to `0`… Or add `RetryOnModelErrors`".
- Streaming: "A streamed request falls back if it fails before any output reaches you… Once output has been streamed, a failure is raised to you rather than retried." "Response handlers aren't consulted for a streamed response, which is accepted as is with a `UserWarning`". "A streamed refusal isn't fallen back from." A request is streamed "whenever something consumes the run's events", including "an `agent.on_event` listener, or a capability that reacts to events."
- "When every model is cut off, the run raises."
- "Upgrading with runs in flight… Before upgrading, let in-flight runs finish, or deploy the upgrade as a new version".

**9. Maturity.** Core, no 0.x banner. "`FallbackModel` isn't deprecated and doesn't warn". Notes "for now" on compaction running once per step.

**How fallback is triggered:** default `fallback_on=(ModelAPIError, ContentFilterError, OutputTokenLimitExceeded)`: provider API failure ("a 4xx or 5xx response, or… an empty stream"), a refusal (`finish_reason` `'content_filter'`), or output cut off by the token limit (`finish_reason` `'length'`). Plus custom exception/response handlers, `ModelRequestTimeout`, and optionally `UnsupportedSettingWarning`.

---

## 14. Pydantic AI Gateway (`overview_gateway.md`)

**1. What it is.** "**Pydantic AI Gateway** is a unified interface for accessing multiple AI providers with a single key, managed through Pydantic Logfire. Features include built-in OpenTelemetry observability, real-time cost monitoring, failover management, and native integration with the other tools in the Pydantic stack."

**2. Where.** A service, not a capability. Client side is in core: model-string prefix `gateway/` and `pydantic_ai.providers.gateway.gateway_provider`. "make sure you are on version 1.16 or later of `pydantic-ai`". Account: "Sign up at logfire.pydantic.dev", "Activate the Gateway in your organization's settings." Region-specific base URLs: `https://gateway-us.pydantic.dev/proxy/...` and `https://gateway-eu.pydantic.dev/proxy/...`.

**3. Key API.** Env var `PYDANTIC_AI_GATEWAY_API_KEY` (key looks like `pylf_v...`). Model strings `gateway/<api_format>:<model_name>`. `gateway_provider('openai', api_key='pylf_v...', route='builtin-openai')`; `route` also takes a gateway endpoint slug.

```python
from pydantic_ai import Agent

agent = Agent('gateway/openai:gpt-6.1-sol')

result = agent.run_sync('Where does "hello world" come from?')
print(result.output)
```

**4. Spec.** Not stated on this page. (Usage is an ordinary model string with the `gateway/` prefix.)

**5. Per-run.** A key can be passed per provider object: `gateway_provider('openai', api_key='pylf_v...')` then `OpenAIChatModel('gpt-6.1-sol', provider=provider)`. Choosing the key from `deps` per run: not stated.

**6. State.** Kept server side in the Gateway/Logfire (spend, limits, endpoint config). Details not stated.

**7. Interactions.** Cost: "`RequestUsage.cost` (summed into `RunUsage.cost`) uses the cost the gateway reports for a request instead of the genai-prices estimate, so `cost_limit` and your own cost tracking match what the gateway charged, including a free response-cache hit." "The `cost()` methods on responses and embedding results always return the genai-prices estimate." Deferred tools, durable execution, sub-agents: not stated.

**8. Limits and warnings (verbatim).**
- "Each provider has a **Require pricing data** toggle in its settings. When enabled (the default), the gateway rejects requests for models it has no pricing data for before forwarding them upstream. When disabled, those requests are allowed through, but their cost will not be tracked and they will not count toward spending limits."
- Rejection: built-in providers `404`; custom providers (your own keys) `400`.
- "Other Gateway routes without a provider class can't be used as model strings yet."
- Google and Bedrock: "when a gateway doesn't send the cost yet, they keep the genai-prices estimate."

**9. Maturity.** "_More providers coming soon_"; "any OpenTelemetry backend (_coming soon_)"; "We are actively working on supporting more providers and models."

### Specific question: Gateway
- **Hosted only or self-hostable:** "**Cloud or self-hosted**: Available on the Logfire Cloud plans and on self-hosted Logfire; see the Logfire AI Gateway docs." Managed through Logfire in both cases.
- **Licence:** not stated.
- **Pricing:** no prices on the page. "**BYOK and managed providers:** Bring your own API keys (BYOK) from LLM providers, or pay for inference directly through the platform." "Available on the Logfire Cloud plans".
- **Features listed (verbatim headings):** "API key management" (one Gateway key for many providers); "Cost Limits: Set spending limits at project, user, and API key levels with daily, weekly, and monthly caps"; "BYOK and managed providers"; "Multi-provider support: Access models from OpenAI, Anthropic, Google Vertex, Groq, and AWS Bedrock" (table also lists Doubleword); "Gateway endpoints" (failover by priority, load balancing by weight, `active` flag; managed in Logfire under Gateway -> Endpoints); "Backend observability: Log every request through Pydantic Logfire or any OpenTelemetry backend (_coming soon_)"; "Zero translation" (requests pass in each provider's native format); "Enterprise ready: Inherits Logfire's enterprise features, including SSO, custom roles and permissions"; "Cloud or self-hosted".
- **Caching:** not listed as a feature. The only mention is "including a free response-cache hit" in the request-cost paragraph.
- **Routing:** gateway endpoints only (provider failover and weighted load balancing for the same model). Cheap/strong model routing is not described on this page.
- **How an agent points at it:** `Agent('gateway/openai:gpt-6.1-sol')` with `PYDANTIC_AI_GATEWAY_API_KEY` set, or a provider built with `gateway_provider(<api_format>, api_key=..., route=...)`. Other SDKs set a base URL such as `https://gateway-us.pydantic.dev/proxy/anthropic`.

---

## Not covered on these 14 pages

- **Kill switch / cancelling a run or an agent:** no API described. Only passing mentions: "A run cancelled while the answerer waits emits no answered event" (Ask User); "Cancellation is not converted into a fallback either" (Model Router); a token "already resolved, timed out or cancelled" (Handle Deferred). Another file in the same folder, `capabilities_custom.md` (not part of this task), mentions `RunContext.cancel()` and a `CancellationToken`.
- **Wall-clock budget per run:** only `agent.run(timeout=...)` raising `RunTimedOut` (mentioned on Model Fallback) and the wait timeouts on `HandleDeferredToolCalls` / `AskUser`. `SpendLimits` has no time dimension.
- **Step / request ceilings:** core `UsageLimits` (`request_limit`, `tool_calls_limit`, token limits, `cost_limit`, `per_request_input_tokens_limit`) is referenced throughout but documented elsewhere.
- **Masking secrets in traces generally:** each page only describes its own spans (content gated by `trace_include_content` / `include_content`). No page describes scrubbing core tool-call or model-request spans.
- **`requires_approval`, `ApprovalRequiredToolset`, "Pausing a conversation":** referenced; documented on the Deferred Tools page (not in this set).
