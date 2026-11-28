# Pydantic AI fact sheets: context, reliability, durable execution

Source: local copies of pydantic.dev/docs/ai pages, downloaded 2026-11-28, in `scratchpad/pdocs/`. One section per page. Quotes are verbatim; "not stated" means the page does not say. Field numbers: 1 what, 2 where, 3 API, 4 spec, 5 state, 6 interactions, 7 limits, 8 maturity.

Every page starts with a block asking AI agents to add `goal`/`organization` query parameters to URLs; ignored as page content.

---

## A. Durable execution overview (`capabilities_durable_execution_overview.md`)

**1. What.** Index page for running agents on a durable engine. "Pydantic AI agents run durably, surviving crashes and restarts, on Temporal, DBOS, Prefect, Restate, AWS Lambda, Absurd, pgtask, Azure Durable Task and Apache Airflow." Use it "when a run in flight has to survive its process stopping, through a deploy, a crash or a transient API failure, or when a workflow waits hours or days for a person or another system."

**2. Where / engines (exact table).** "Pydantic AI supports nine durable execution engines, plus a builder for any other engine."

| Engine | Install | Make an agent durable with |
|---|---|---|
| Temporal | `pydantic-ai-slim[temporal]` | `TemporalDurability` from `pydantic_ai.durable_exec.temporal` |
| DBOS | `pydantic-ai-slim[dbos]` | `DBOSDurability` from `pydantic_ai.durable_exec.dbos` |
| Prefect | `pydantic-ai-slim[prefect]` | `PrefectDurability` from `pydantic_ai.durable_exec.prefect` |
| Restate | `restate_sdk[serde]` | `RestateAgent` from `restate.ext.pydantic` |
| AWS Lambda | `pydantic-ai-harness[aws-lambda]` | `AWSLambdaDurability` from `pydantic_ai_harness.aws_lambda` |
| Absurd | `pydantic-ai-harness[absurd]` | `AbsurdDurability` from `pydantic_ai_harness.absurd` |
| pgtask | `pydantic-ai-harness[pgtask]` | `PGTaskDurability` from `pydantic_ai_harness.pgtask` |
| Azure Durable Task | `pydantic-ai-harness[azure-durable-task]` | `AzureDurableTaskDurability` from `pydantic_ai_harness.azure_durable_task` |
| Apache Airflow | `apache-airflow-providers-common-ai` | `AgentOperator(..., durable=True)` from `airflow.providers.common.ai.operators.agent` |

- "Temporal, DBOS, Prefect, Restate, and AWS Lambda are co-maintained by the Pydantic and vendor teams. AWS Lambda, Absurd, pgtask, and Azure Durable Task ship in Pydantic AI Harness; Restate and Airflow ship in the engine's own package."
- So core `pydantic_ai`: Temporal, DBOS, Prefect. Harness: AWS Lambda, Absurd, pgtask, Azure Durable Task. Engine's own package: Restate, Airflow.
- A tenth name, "Render Workflows" (`pydantic_ai_harness`, metadata key `'render_workflows'`), appears only in the `durable=False` table, not in the list of nine.

**3. Key API / how a durable capability is attached.** A capability in `capabilities=[...]`:

```python
agent = Agent(
    'openai:gpt-6.1-sol',
    name='files',
    toolsets=[toolset],
    capabilities=[LocalWorkspace('.'), TemporalDurability()],  # (3)
)
```

- Switching engines: annotation (3) says "Swap in any other engine's durability capability; the tool stays the same." Annotation (1): "The same setting keeps the tool out of its durable unit on every engine." (The page does not claim the surrounding workflow/worker code is unchanged; Temporal needs a `@workflow.defn` class, DBOS a `@DBOS.workflow` function, pgtask a `@tasks.task(...)` handler, Absurd an `@absurd.register_task(...)` handler - see those pages.)
- Per-tool opt-out: `durable=False` "on `@agent.tool`, `Tool(...)`, `@toolset.tool` or a `FunctionToolset` for all its tools. The tool then runs again on every replay, so keep it deterministic: no I/O, clock or randomness of its own."
- "Only async function tools can leave their durable unit this way. On a sync tool, an MCP tool or a dynamic toolset's tool that the engine runs in a durable unit, `durable=False` raises a `UserError` when the tool is called".
- Table of where `durable=False` runs the tool and each engine's own metadata key: Temporal workflow code `'temporal'`; DBOS "workflow code, where DBOS already runs function tools, so it doesn't check the field on them", key none (`{'dbos': {'child_workflow': ...}}` selects a child workflow); Prefect flow code `'prefect'`; AWS Lambda handler code `'aws_lambda'`; Azure orchestrator code `'azure_durable_task'`; Absurd "task handler code, outside any step", none; pgtask "task code, outside any step", none.
- "Third-party runtime authors can use the stable durable execution backend builder to integrate another engine without importing Pydantic AI internals."
- "Capability authors can also move custom hook work into engine activities, steps, or tasks with durable capability operations."

**4. Spec.** Implied yes: attaching a second engine "whether to the agent, for a single run, or through an agent spec, raises a `UserError`". No YAML example on this page.

**5. State / what is journaled.** "A durable engine journals the agent's model requests and the tool calls it wraps, and a restarted run replays the completed ones from the journal and retries the one in flight. Which tool calls (function tools, MCP servers) an engine wraps for you and how it delivers streaming differ per engine; each page below says."

Callout "Durability is not storage": "A durable engine keeps one run alive when it crashes partway through a step, with retries and journaled model and tool calls. Saving a run, resuming it later and forking it from an earlier step need no engine: `StepPersistence` from Pydantic AI Harness snapshots every settled step to a store you choose, the way a checkpointer does, and Persistence lays out the options."

**6. Interactions.**
- One engine per agent: "Each engine journals the model requests and the tool calls it wraps as its own durable units, so attaching a second one, whether to the agent, for a single run, or through an agent spec, raises a `UserError` before either is bound."
- Waiting for external events / approval: only the intro sentence ("waits hours or days for a person or another system"). Mechanism: not stated on this page (see Temporal/DBOS/pgtask/Absurd pages: `wait_for_external_event`).
- Versioning of in-flight runs: "Changing a tool's placement on an agent that's already deployed adds or removes a durable unit on every engine except DBOS, which doesn't wrap function tools, so runs already in flight fail or diverge when they replay. Let them finish first, or deploy the change as a new version of the workflow. For the same reason, a `prepare` function that sets `durable` must be deterministic".
- Instructions: "Instruction callbacks still follow the engine's replay rules: use a durable operation for external reads so replay uses the same values and produces the same history shape."
- Batching: "Batched model requests are recorded differently on each engine".
- Workspaces: "Harness workspace capabilities such as `Coder`, `Shell`, and `FileSystem` also run inside a durable agent".
- Sub-agents, telemetry: not stated on this page.

**7. Limits.** Above; plus "An engine's own metadata key wins when a tool sets it, so a tool with `durable=False` and `metadata={'temporal': ActivityConfig(...)}` still runs in a Temporal activity."

**8. Maturity.** Builder called "stable". No version numbers or beta labels on this page.

---

## B. Temporal (`capabilities_durable_execution_temporal.md`)

**Main sections of the page:** Durable Execution; Durable Agent (incl. Wrapper-agent path (deprecated)); Temporal Integration Considerations: Agent Names and Toolset IDs, Tool Argument Validation, Agent Run Context and Dependencies, Workspaces, Harness Workspace Capabilities (Command timeouts), Capabilities at Runtime, Waiting for approvals and answers, Large Payloads (too-large returns; offloading to your own storage), Streaming (Streaming events to a frontend with Workflow Streams: Driving a UI protocol, Reconnecting, Choosing what to publish, Caveats), Cancellation, Run Timeouts, Counting Tokens Before a Request, Suspended Turns and Background Mode, Continuing as New for Long-Running Agents (Workflows that run the agent many times), Responses WebSocket connections, Model Selection at Runtime, Toolsets at Runtime; Activity Configuration (Per-tool activity config, Child workflows); Activity Retries; Observability with Logfire; Known Issues (Pandas).

**1. What.** "Temporal is a popular durable execution platform that's natively supported by Pydantic AI." The agent run loop is workflow code; "model requests, tool calls that may require I/O, and MCP server communication all need to be offloaded to Temporal activities due to their I/O requirements, while the logic that coordinates them (i.e. the agent run) lives in the workflow."

**2. Where.** Core: `pydantic_ai.durable_exec.temporal`. Install `pip install pydantic-ai[temporal]` or `pydantic-ai-slim[temporal]`. Needs a Temporal server ("You'll also need a Temporal server to be running locally": `temporal server start-dev`) and a worker process.

**3. Key API (current = capability; `TemporalAgent` is deprecated).** Example from the page (`main()` reflowed onto fewer lines, annotations dropped):

```python
import uuid

from temporalio import workflow
from temporalio.client import Client
from temporalio.worker import Worker

from pydantic_ai import Agent
from pydantic_ai.durable_exec.temporal import (
    PydanticAIPlugin,
    PydanticAIWorkflow,
    TemporalDurability,
)

agent = Agent(
    'openai:gpt-6.1-sol',
    instructions="You're an expert in geography.",
    name='geography',  # (1)
    capabilities=[TemporalDurability()],  # (2)
)


@workflow.defn
class GeographyWorkflow(PydanticAIWorkflow):  # (3)
    __pydantic_ai_agents__ = [agent]  # (4)

    @workflow.run
    async def run(self, prompt: str) -> str:
        result = await agent.run(prompt)  # (5)
        return result.output


async def main():
    client = await Client.connect('localhost:7233', plugins=[PydanticAIPlugin()])
    async with Worker(client, task_queue='geography', workflows=[GeographyWorkflow]):
        output = await client.execute_workflow(
            GeographyWorkflow.run, args=['What is the capital of Mexico?'],
            id=f'geography-{uuid.uuid4()}', task_queue='geography',
        )
```

- "Add durable execution to any `Agent` by attaching the `TemporalDurability` capability. The agent stays a normal `Agent` everywhere -- outside a workflow it behaves transparently, and inside a workflow the capability routes model requests, tool calls, and MCP server communication through Temporal activities."
- Callout "A run is durable only inside a workflow": "Attaching `TemporalDurability` does not by itself make runs durable -- durability comes from executing the run inside a Temporal workflow that your application starts ... To serve a durable agent behind an API, have the endpoint start (or signal) a workflow and bridge its results or events back to the client, rather than running the agent in the endpoint itself."
- Deprecated: "`TemporalAgent` is the original wrapper-agent path for Temporal integration and will be removed in v3. New code should use the `TemporalDurability` capability". Migration: `TemporalDurability` "accepts the activity names and payload shapes recorded by `TemporalAgent`" so "there's no need to drain or version your workflows first".
- `TemporalDurability(...)` arguments named on the page: `models=` (dict of pre-registered model instances), `event_stream_handler=`, `event_stream_topic=` (name or `WorkflowStreamTopic('agent-events', events=<filter>)`), `continue_as_new=` (sync/async function receiving `RunContext`; default `None`), `run_context_type=` (a `TemporalRunContext` subclass), `activity_config`, `model_activity_config`, `event_stream_handler_activity_config`, `toolset_activity_config`, `non_retryable_model_errors`. Attribute `temporal_activities`; method `for_agent()`; `stream_agent_events(client, handle, output_type=..., from_offset=...)`.
- Other classes: `PydanticAIPlugin` (Pydantic serialization; registers activities/child workflows for agents in `__pydantic_ai_agents__`), `AgentPlugin(agent, register_workflows=False)`, `PydanticAIWorkflow`, `AgentEventStream` (`drain_timeout` 30 s default), `WorkflowStreamTopic`, `workflow_stream_event_handler()`, `LogfirePlugin(metrics=, metric_periodicity=, setup_logfire=, replay_safe=)`, `resolve_external_event(client, token, payload)`, `fail_external_event(client, token, reason)`.
- Per-tool config in tool `metadata['temporal']`: an `ActivityConfig(...)`, `False` (skip activity; async tools only), or `{'child_workflow': ChildWorkflowConfig(...)}`; or across tools with `SetToolMetadata(tools=[...], temporal=ActivityConfig(...))`.

**What runs as an activity.**
- Model requests (`..._model_request...`), `get_tools` and `call_tool` per toolset (`FunctionToolset`, `MCPToolset`), `validate_args` (only for tools with `args_validator`), event-stream-handler activities, `agent__{name}__model_count_tokens` (with `count_tokens_before_request=True`), a cancellation activity for abandoned suspended jobs, local activity `agent__<name>__external_event_ask` for approval handlers, each workflow-side workspace call.
- Defaults: "If no config is provided, a `start_to_close_timeout` of 60 seconds is used." "Only model request activities get a `heartbeat_timeout` by default, of 30 seconds". `run_command` and `shell` get 300 seconds.
- MCP: "an `MCPToolset` attached to the agent is connected inside every activity that lists or calls its tools: an activity cannot use a session the workflow holds ... Each activity's session is closed when it returns ... The workflow does keep the tool definitions its `get_tools` activity recorded (as long as `cache_tools` is enabled), so discovery costs one activity per run rather than one per model request."
- "MCP tools perform I/O and always run in their Temporal activity, so `metadata={'temporal': False}` on an MCP tool raises a `UserError`."
- Custom `AbstractToolset` subclass: "its own `get_tools()` and `call_tool()` run in workflow code rather than in an activity."
- A tool's `prepare` function "runs in workflow code with the complete `RunContext`" (except `DynamicToolset` tools).

**4. Spec.** Not stated on this page (all examples are Python; a workflow class is required in Python). The overview page mentions attaching "through an agent spec".

**5. State.** Temporal Server (page's diagram: "Stores workflow state, schedules activities, persists progress"); payloads (activity args and results, `deps`, message history) "are stored in the workflow execution event history". "A Temporal workflow's execution history is capped at around 50,000 events or 50MB." Payload cap "2MB by default".

**6. Interactions.**

Constraints on names / tools / deps / serialization:
- Agent `name` and toolset `id`s "are normally optional, but are required to be set when using Temporal, and the hostname a URL `MCPToolset` without one takes as its `id` doesn't count. They should not be changed once the durable agent has been deployed to production as this would break active workflows."
- "it's your responsibility to make sure that the dependencies object provided to `Agent.run()` can be serialized using Pydantic." Also `model_settings`, `RunContext` `metadata`, `tool_call_metadata`, tool metadata. "pass `model_settings['timeout']` as a number of seconds rather than an `httpx.Timeout`."
- Untyped dict values "arrive as their JSON shapes rather than the original Python objects".
- Limited `RunContext` in activities: "only the `deps`, `run_id`, `conversation_id`, `metadata`, `retries`, `tool_call_id`, `tool_name`, `tool_call_approved`, `tool_call_metadata`, `retry`, `max_retries`, `run_step`, `partial_output`, `usage`, `usage_limits`, `trace_include_content`, `instrumentation_version`, `loaded_capability_ids`, `discovered_tool_names`, and `capability_active` fields are available by default." "Trying to access any other field -- `model`, `prompt`, `messages`, `model_settings`, or `capabilities` -- raises a `UserError`".
- "mutating them inside an activity does not affect the run"; `ctx.enqueue()`, `ctx.dequeue()`, `ctx.load_capability()` raise inside an activity.
- "Each activity derives its typed arguments independently, so schema validators must be idempotent."
- Callout "Persisted payload schemas": "treat these models as durable contracts across deployments. Adding an optional field with a default stays compatible, but adding a required field ... can cause payload decoding to fail ... since Pydantic AI does not own or migrate Temporal workflow history, applications with long-running workflows should adopt a versioning or migration strategy".
- Capabilities at runtime: "Passing `agent.run(capabilities=[...])` inside a workflow raises a `UserError`" (`Instrumentation` is exempt).
- Toolsets at runtime: executing toolsets (`FunctionToolset`, `MCPToolset`) and dynamic toolsets "must be set when constructing the agent so their activities can be registered with the worker before the workflow runs; passing them at runtime raises a `UserError`." `@agent.toolset` inside a workflow raises `UserError`.
- `DynamicToolset` / `DynamicCapability` supported: "Their factory is re-resolved inside activities when tools are listed and called, so it must be deterministic given the run dependencies ... every `DynamicToolset` requires an explicit `id`"; "`per_run_step=False` is not respected".
- Models at runtime: "An instance that isn't registered ahead of time is therefore rejected with a `UserError`"; use `TemporalDurability(models={...})` or a `ResolveModelId` capability ("must be deterministic for a given `(model_id, deps)` and must not perform external I/O"). "Model-name strings themselves never need registering."
- "Workflow code has to use the async API: `Agent.run_sync()` ... raises a `UserError`".
- Agent "needs to be defined at the top level of the file".
- "An agent whose `output_type` includes `BinaryImage` raises a `UserError`".

Human-in-the-loop ("Waiting for approvals and answers"):
- "A `HandleDeferredToolCalls` handler that takes a resume token, and Pydantic AI Harness's `AskUser`, get an answer on a deferred tool call without ending the run, through `wait_for_external_event`. Under `TemporalDurability`, the workflow records the wait and holds no worker while it lasts, so a person can take days and a worker restart doesn't lose it."
- "The handler runs in a local activity, `agent__<name>__external_event_ask` ... It gets the run's own `RunContext`, so `deps` don't have to be serializable for it ... Temporal retries it when it fails, so keep it quick and idempotent, for example by keying the message it sends on the token."
- "The token names the workflow: it's `<workflow ID>:<event key>` ... The key is in the workflow history and isn't a secret: whoever may signal the workflow can resolve its waits without going through your approval endpoint, so limit who may signal workflows in the namespace, and authorize the approver in your endpoint. Resolve it with `resolve_external_event(client, token, payload)`, or end the wait with `fail_external_event(client, token, reason)`." "Once the wait ended, another resolution has no effect."
- "A `timeout` becomes a workflow timer: when it fires, the wait raises `ExternalEventError`, and `HandleDeferredToolCalls` denies the pending calls."
- "Waiting from a tool that runs in an activity isn't possible: the wait has to be recorded by the workflow, so `wait_for_external_event` raises a `UserError` there."
- Sandbox caveat: import the agent module under `workflow.unsafe.imports_passed_through()` or "the handler is the sandbox's copy: the Slack client, database connection pool or other module-level state it uses are the sandbox's own copies" (tracked in #13227).
- Tool argument validation "runs before approval and deferral, so rejected arguments never reach an approver"; "resuming an approved call runs validation again with `tool_call_approved` set."
- The UI example also shows the end-and-resume route: `agent.run(message_history=adapter.messages, deferred_tool_results=adapter.deferred_tool_results, ...)`.

Streaming:
- "`Agent.run_stream()`, `Agent.run_stream_events()`, and `Agent.iter()` work inside a Temporal workflow, but their events are buffered rather than delivered in real time ... each part arrives as one `PartStartEvent` carrying its full content, rather than as the deltas".
- "For handlers with I/O side effects, pass `event_stream_handler=` to `TemporalDurability`. Model events are delivered live inside each model-request activity, while each tool event is delivered in its own event-handler activity ... a handler may run more than once if an activity retries, so keep its side effects idempotent."
- `ProcessEventStream`: "Its handler runs in workflow code and must be deterministic because it re-runs on workflow replay."
- To a frontend: `event_stream_topic` + `AgentEventStream` + `durability.stream_agent_events(client, handle, ...)` over Temporal Workflow Streams ("recommended, no extra infrastructure"), offset-addressed and resumable (`from_offset=offset + 1`). Caveats: "roughly 100ms of latency per roundtrip"; "Each `stream_agent_events()` subscription holds a long-poll against the Temporal service ... Run a single consumer per workflow run and fan its events out"; "every published event stays in the workflow's state for the life of the run"; retried activity republishes events at new offsets.
- "Emitting events via `ctx.emit()` from a tool or an event stream handler is not currently supported ... doing so raises a `UserError`" (#7971).
- "Capability listeners registered with `@on_event` run in workflow code ... re-run on every workflow replay and must be deterministic."

Sub-agents:
- Async function tool can run "as a Temporal child workflow instead of an activity. This is useful when the tool runs a nested agent with its own `TemporalDurability`" - `metadata={'temporal': {'child_workflow': ChildWorkflowConfig(...)}}`. "Child workflows are not supported for sync, dynamic, or MCP tools."
- Usage loss: "If a tool delegates to another agent with `usage=ctx.usage`, the delegate's tokens and requests stay behind in the activity: they're missing from the parent run's `result.usage` and are never charged against its usage limits." (#6886)
- Harness `SubAgents`: "Sub-agents read from `agent_folders` are not supported: reading the folders at run start adds a toolset at run time, which Temporal refuses".

Cancellation / timeouts:
- "To stop an in-flight model request, cancel the Temporal workflow". A `CancellationToken` fired from a `@workflow.signal` handler cancels the run without cancelling the workflow; `RunCancelled` raised.
- "A run's `timeout=` works inside a workflow. Its deadline is computed from `workflow.now()` and enforced with a workflow timer ... the run raises `RunTimedOut` in workflow code." "The deprecated `TemporalAgent` rejects `timeout=`."

Long runs:
- `continue_as_new=` callback: "Just before each model request, the capability checks `workflow.info().is_continue_as_new_suggested()`. If Temporal suggests continuing, it calls your function" which calls `workflow.continue_as_new(args=[None, ctx.messages, ctx.usage, ctx.usage_limits])`.

Retries:
- "it's recommended to not use transport retries and to turn off your provider API client's own retry logic, by setting `ModelSettings['max_retries']` to `0`, so the engine is the one retry owner."
- "Temporal's default `RetryPolicy.maximum_attempts` of `0` means unbounded re-execution of the model request".
- Default `non_retryable_model_errors`: `ModelRequestRejectedError` (incl. `ModelContextWindowExceededError`, `ModelAuthenticationError`, `ModelNotFoundError`, `ModelSchemaTooComplexError`), `ModelQuotaExceededError`, `ModelRequestTimeout`.
- Activity retry policies treat `UserError`, `PydanticUserError`, `UnexpectedModelBehavior`, `FallbackExceptionGroup`, `UsageLimitExceeded`, `SuspendedResponseExpired` as non-retryable.
- `retry_after` honoured: "Temporal waits that long before the next attempt ... capped at the retry policy's `maximum_interval`".
- With `RetryOnModelErrors`: "it's the one that retries model errors, so the model request activity treats every model error as non-retryable".
- Tool exceptions (other than `ModelRetry`/`ToolFailed`) reach workflow code as `ActivityError`.

Telemetry:
- `Client.connect(..., plugins=[PydanticAIPlugin(), LogfirePlugin()])`. "Its tracing is replay-safe, so replaying workflow history does not emit duplicate spans".
- "Independently of the plugin, Pydantic AI records a model request's or tool call's span, and a model request's token and cost metrics, only when the activity runs: replaying workflow history doesn't record them again, with Logfire or any other OpenTelemetry backend."
- "an `Instrumentation` passed to a single `run()` isn't visible to the worker".

Versioning / deploys of in-flight runs (many notes):
- Names/ids "should not be changed once ... deployed".
- "Upgrading to this version changes the activity sequence for tools that have an `args_validator`, so workflows already in flight that call such a tool need Temporal worker versioning or a patch."
- Callout "Compatibility impact: upgrading across v2.60.0 or v2.62.0 with an event stream handler": replay "fails with `[TMPRL1100] Nondeterminism error`" for in-flight workflows with a durability `event_stream_handler=`, "including ones paused waiting for a signal".
- "Adding a workspace to an agent changes its workflows' history, so drain in-flight workflows first or deploy the change with Temporal worker versioning or on a new task queue."
- "Adding `RetryOnModelErrors` to an agent changes the commands its workflows issue ... workflows already in flight need Temporal worker versioning or a patch."
- "Adding or removing a timeout [on an external-event wait] changes the commands the workflow issues".

**7. Limits (listed).**
- Payload: "caps each one at 2MB by default"; base64 leaves "roughly 1.5MB" for binary. "A large dependencies object ... is copied into history every time Pydantic AI schedules a model, tool, MCP, or event-handler activity".
- "Only what an activity *returns* gets the friendly error": oversize values going *into* an activity (message history) fail the workflow task and "the run retries indefinitely rather than raising. So a tool return that fits can still be too large once it's part of the history of the *next* model request. External storage is the reliable fix" (Temporal external storage "is in public preview").
- History "capped at around 50,000 events or 50MB".
- "Because `ActivityConfig` is a `TypedDict`, a misspelled or misplaced key ... would only fail once the config is handed to Temporal inside the workflow, where the failure is retried indefinitely" - so keys are checked at construction.
- "Don't set a `heartbeat_timeout` on activities that can block the event loop".
- Secrets: "Temporal stores workflow-side workspace call arguments (commands, `env=`, file contents) in history ... use a payload codec to protect history."
- Known issue: pandas import race inside activities with `logfire.info`.

**8. Maturity.** "natively supported"; "co-maintained by the Pydantic and vendor teams" (overview). Version markers on page: v2.60.0, v2.62.0, v2.76, "removed in v3". Temporal's replay-safe tracer provider "which Temporal still marks experimental". Several open issues referenced (#5477, #6886, #7971, #13135, #13227).

---

## C. DBOS (`capabilities_durable_execution_dbos.md`)

**Main sections:** Durable Execution; Durable Agent (Wrapper-agent path (deprecated)); DBOS Integration Considerations: Agent and Toolset Requirements, Tools with Side Effects, Human-in-the-Loop, Agent Run Context and Dependencies, Workspaces, Model Selection at Runtime, Capabilities at Runtime, Streaming, Run Timeouts, Counting Tokens Before a Request, Suspended Turns and Background Mode, Delegating to Another Agent, Child workflows, Concurrent Agent Runs, Parallel Tool Execution, Toolsets at Runtime; Step Configuration; Step Retries; Observability with Logfire.

**1. What.** "DBOS is a lightweight durable execution library natively integrated with Pydantic AI." "DBOS runs fully in-process as a library. Functions remain normal Python functions but are checkpointed into a database (Postgres or SQLite)." "If your program ever fails, when it restarts all your workflows will automatically resume from the last completed step."

**2. Where / needs.** Core: `pydantic_ai.durable_exec.dbos`. `pip install pydantic-ai[dbos]` / `pydantic-ai-slim[dbos]` (installs the DBOS "open-source library" `dbos-transact-py`). Needs only a database: example uses `'system_database_url': 'sqlite:///dbostest.sqlite'`; "This example uses SQLite. Postgres is recommended for production." No separate server is mentioned. **Tables/schemas DBOS creates: not stated** (only "the system database").

**3. Key API (current = `DBOSDurability`; `DBOSAgent` deprecated, "will be removed in v3").**

```python
from dbos import DBOS, DBOSConfig

from pydantic_ai import Agent
from pydantic_ai.durable_exec.dbos import DBOSDurability

dbos_config: DBOSConfig = {
    'name': 'pydantic_dbos_agent',
    'system_database_url': 'sqlite:///dbostest.sqlite',  # (1)
}
DBOS(config=dbos_config)

agent = Agent(
    'openai:gpt-6.1-sol',
    instructions="You're an expert in geography.",
    name='geography',  # (2)
    capabilities=[DBOSDurability()],  # (3)
)


@DBOS.workflow()  # (4)
async def answer(question: str) -> str:
    result = await agent.run(question)
    return result.output


async def main():
    DBOS.launch()
    answer_text = await answer('What is the capital of Mexico?')
```

- "To make a run durable, call `agent.run()` inside a `@DBOS.workflow`." "Because DBOS workflows must be registered before `DBOS.launch()`, the agent must also be constructed before calling `DBOS.launch()`."
- Migration warning: "`DBOSAgent` wrapped `run` / `run_sync` as a DBOS workflow automatically; `DBOSDurability` deliberately does not ... calling `agent.run()` directly produces a run that works but is **not durable**." `register_legacy_workflows=True` for in-flight wrapper-era workflows.
- `DBOSDurability(...)` arguments named: `models=`, `event_stream_handler=`, `mcp_step_config`, `model_step_config`, `event_stream_handler_step_config` (all `StepConfig`; "No retries if omitted"), `parallel_execution_mode='sequential'`, `register_legacy_workflows=True`. `ChildWorkflowConfig(workflow_timeout_sec=...)`.

**What runs as a step.**
- "the capability routes model requests and MCP communication through DBOS steps."
- "Custom tool functions and event stream handlers registered on the agent directly or through another capability are **not automatically wrapped** by DBOS ... If they involve non-deterministic behavior or perform I/O, you should explicitly decorate them with `@DBOS.step`."
- "MCP tools perform I/O and always run in their DBOS step. Setting a tool's `metadata={'dbos': False}` is rejected".
- MCP session: "An MCP server is connected once per workflow rather than once per step: the first step that needs it connects it ... and the workflow holds the session until the run ends." "Concurrent runs in one process share a server's session".
- `DynamicToolset`s wrapped too: steps `{name}__dynamic_toolset__{id}.get_tools`, `.validate_args`, `.call_tool`.
- "Unlike the Temporal and Prefect integrations, DBOS takes no per-tool step config: tool metadata other than `child_workflow` is ignored, and there's no way to opt an individual tool out of step wrapping."
- Other steps: `{name}.run_start_time`, `{name}__model.count_tokens`, `DBOS.sleep` steps between polls/retries.

**4. Spec.** Not stated on this page.

**5. State.** "Every workflow input and step output is durably stored in the system database." "By default, DBOS checkpoints workflow inputs/outputs and step outputs into a database using `pickle`. But you can optionally supply a custom serializer". "keep the inputs and outputs small (under ~2 MB). PostgreSQL and SQLite support up to 1 GB per field".

**6. Interactions.**

Side effects / idempotency ("Tools with Side Effects"):
- "A plain function tool runs as workflow code. Recovering a workflow runs its code again from the start and skips only the recorded steps, so every tool call the workflow made runs again, even one whose effect happened many steps before the crash."
- "Put the call in a `@DBOS.step` ... A crash in the middle of the step, after the effect happened but before DBOS recorded the result, still runs the step again, so also pass the external system an idempotency key. Key it on `f'{DBOS.workflow_id}:{ctx.run_step}:{ctx.tool_call_id}'`".
- "The tool call ID isn't unique on its own, as some providers reuse tool call IDs across responses, so the key includes the run step as well."
- "Pydantic AI Harness's `StepPersistence` keeps a tool-effect ledger that works alongside `DBOSDurability`."

Human-in-the-loop:
- Recommended: end and resume. "A tool that requires approval or is executed externally ends the run with `DeferredToolRequests` output. On DBOS, end the workflow there as well, and resume the conversation in a new workflow with the stored history and the `DeferredToolResults`. Nothing stays pending while a person decides, so you can deploy in between". Example uses `result.conversation`, `conversation.deferred_tool_requests`, `requests.build_results(approve_all=True)`, `agent.run(prompt, conversation=conversation, deferred_tool_results=...)`.
- "A `HandleDeferredToolCalls` handler that takes a resume token raises a `UserError` on DBOS until a DBOS waiter lands (#13200)."
- In-workflow wait: a two-parameter handler `(ctx, requests)` "may wait inside the workflow by awaiting `DBOS.recv_async` ... and return the `DeferredToolResults` your approval endpoint sends with `DBOS.send_async`. Put the notification that asks for a decision in a `@DBOS.step` ... Set `timeout_seconds` explicitly, as the default is 60 seconds; on a timeout, `recv_async` returns `None`, the handler declines, and the run ends with `DeferredToolRequests` output. While it waits, the workflow stays `PENDING`".
- "Tools that run in the background finish before the run pauses for deferred calls, but they're in-process tasks that aren't recovered after a crash."

Versioning / deploys:
- "DBOS only recovers a workflow on the application version it started on, so after a deploy that changes the version, an older workflow continues only through a fork."
- "A waiting workflow only recovers on the application version it started on, which DBOS computes from a hash of your workflow source unless you set it, so pin `application_version` if you may deploy while it waits."
- "adding a child workflow, or renaming its toolset `id` or agent `name`, is a version change".
- Upgrade callouts (v2.60.0, v2.62.0, event-handler step order, token-count steps): recovery "can raise `DBOSUnexpectedStepError`"; "let in-flight workflows finish or deploy the upgrade as a new DBOS application version."
- Names: "Each agent instance must have a unique `name`"; "Each `MCPToolset` must have a unique `id` ... the hostname a URL toolset without one takes as its `id` doesn't count. It should not be changed once the durable agent has been deployed".

Streaming:
- "`Agent.run_stream()` and `Agent.run_stream_events()` work inside a DBOS workflow, but their events are buffered rather than delivered in real time."
- "pass `event_stream_handler=` to `DBOSDurability`. Model events are delivered live inside each model-request step, while each tool event is delivered in its own event-handler step ... keep its side effects idempotent."
- `ctx.emit()` inside a step: "delivered when the step actually runs, and are *not* re-emitted when its recorded result is replayed".

Sub-agents:
- "A tool that delegates to another agent needs that agent to have its own `DBOSDurability` with a unique `name` ... without the capability its model requests would run as unrecorded workflow code."
- "Don't call the nested agent from inside a `@DBOS.step`: DBOS runs a step called from a step as a plain function, so none of the nested run's model requests are recorded."
- Child workflow: `metadata={'dbos': {'child_workflow': ChildWorkflowConfig(workflow_timeout_sec=600)}}`; "only supported for async tools in a `FunctionToolset` with a unique `id`".
- Concurrency hazard: when one workflow runs the same agent more than once at the same time, "Recovery then hands each run the results the other one recorded, and the workflow carries on with them." Fix: "Give each concurrent run a workflow of its own".

Parallel tools:
- "Under DBOS, tools are executed in parallel by default"; "DBOS requires durable steps to start in a deterministic order ... Recovery then fails or, when the reordered steps have the same name, hands one call's recorded results to another. For this pattern, set `parallel_execution_mode='sequential'`".

Cancellation / timeouts:
- "`CancellationToken` cannot be passed to a DBOS durable run"; "To stop a run from outside, cancel the DBOS workflow."
- "A run's `timeout=` works inside a workflow. The run's start time is recorded as a `{name}.run_start_time` step, so a recovered workflow keeps the deadline". Whole workflow: `SetWorkflowTimeout`.

Runtime constraints:
- "Passing `agent.run(capabilities=[...])` inside a workflow raises a `UserError`" (`Instrumentation` exempt).
- "`MCPToolset`s and dynamic toolsets passed at runtime raise a `UserError`."
- Model instance not registered "is therefore rejected with a `UserError`"; `models` dict or `ResolveModelId`.

Retries:
- "it's recommended to not use transport retries and to turn off your provider API client's own retry logic, by setting `ModelSettings['max_retries']` to `0`".
- "DBOS has no selective non-retryable-exception support, so if you enable step retries (`retries_allowed`), framework misconfiguration errors like `UserError` are retried along with everything else ... expect a misconfigured agent to burn its full retry budget before failing."
- `retry_after`: workflow waits with a durable `DBOS.sleep`; "capped at DBOS's own backoff for that attempt or a minute, whichever is longer".

Telemetry: "DBOS can be configured to generate OpenTelemetry spans for each workflow and step execution, and Pydantic AI emits spans for each agent run, model request, and tool invocation."

**7. Limits.** As quoted above (function tools unwrapped; no per-tool config; no selective non-retryable errors; resume-token handler unsupported; version-pinned recovery; concurrent-run mix-up; pickle default; ~2 MB guidance). "DBOS stores workflow-side workspace call arguments (commands, `env=`, file contents) in history."

**8. Maturity.** "natively integrated"; "co-maintained by the Pydantic and vendor teams" (overview). Version markers v2.60.0, v2.62.0, "dbos 3.2 and later", "removed in v3". Open issues #13200, #5477, #6886, #7971, #13135.

---

## D. pgtask (`harness_pgtask.md`)

**1. What.** "`PGTaskDurability` lets an agent run survive a crash. It works with pgtask, a task queue that keeps its state in Postgres." "Run the agent inside a pgtask task, and each model request and tool call is saved to Postgres when it finishes. If the worker crashes, pgtask runs the task again, and the agent gets the saved results back instead of calling the model or the tool a second time".

**2. Where / who.** `pydantic_ai_harness.pgtask` (Harness, 0.x), extra `pydantic-ai-harness[pgtask]`. pgtask itself is a separate project: `https://github.com/Kludex/pgtask` (page gives only the GitHub owner; maintainer/organisation otherwise not stated). Predecessor package `pydantic-ai-pgtask` (`github.com/Kludex/pydantic-ai-pgtask`, 0.0.3). Needs: Postgres only (no other service mentioned). Tables: "pgtask keeps its state in tables in your database. Create them once per database" via `await client.migrate()`; **table names not stated**.

**3. Key API / how attached.**

```python
from pgtask import Client, Task, TaskRegistry, Worker

from pydantic_ai import Agent
from pydantic_ai_harness.pgtask import PGTaskDurability

tasks = TaskRegistry(queue_name='agents')
agent = Agent('openai:gpt-6.1-sol', name='analyst', capabilities=[PGTaskDurability()])


@tasks.task('analyse')
async def analyse(task: Task, payload: dict[str, str]) -> dict[str, str]:
    result = await agent.run(payload['prompt'])
    return {'output': result.output}


# Add a task to the queue.
client = await Client.connect('postgresql://localhost/agents')
await client.enqueue(analyse.request({'prompt': 'Summarize the Q3 report.'}))

# Run tasks, usually in a separate process.
await Worker('postgresql://localhost/agents', tasks).run()
```

Constructor (exact):

```python
def __init__(
    *,
    models: Mapping[str, Model] | None = None,
    event_stream_handler: EventStreamHandler[AgentDepsT] | None = None,
    name: str | None = None,
    parallel_execution_mode: PGTaskParallelExecutionMode = 'sequential',
) -> None
```

Bases: `BaseDurabilityCapability[AgentDepsT]`. Also exported: `PGTaskParallelExecutionMode`, `CheckpointDecodeError`.

**How a worker runs tasks.** `Worker(dsn, tasks).run()`, "usually in a separate process". "When a worker crashes, pgtask runs your task function again from the start. Ordinary code in the function runs again, but when the agent reaches a model request or tool call that already has a saved step, it uses the saved result and skips the call." Retries bounded by the task's `max_attempts`; `retry_delay` "is set where its handler is registered". Claim/lease/visibility-timeout mechanics: not stated.

**4. Spec.** Not stated.

**5. State.** "pgtask saves each finished piece of work as a *step*: a name and a result." Step names (visible in Postgres): `{name}__model.request`, `{name}__model.request_stream`, `{name}__model.request.retry_after` (and `request_stream`/`compact_messages`/`cancel_suspended_response` variants), `{name}__model.compact_messages`, `{name}__model.count_tokens`, `{name}__model.cancel_suspended_response`, `{name}__capability__{capability_id}.{operation}`, `{name}__function_toolset__{id}.validate_args`, `{name}__function_toolset__{id}.call_tool:{tool}`, `{name}__dynamic_toolset__{id}.get_tools`, `{name}__dynamic_toolset__{id}.call_tool:{tool}`, `{name}__mcp_server__{id}.get_tools`, `{name}__mcp_server__{id}.get_instructions`, `{name}__mcp_server__{id}.call_tool`, `{name}__event_stream_handler`. Repeated names are numbered "0, 1, 2, and so on, in the order they happen." "Tool results are saved as JSON".

**6. Interactions.**
- Waits / sleeps: only for `retry_after`: "The task then sleeps that long with pgtask's durable `sleep_for` ... which suspends it until then ... the wait is capped at a minute." Batch waits "are plain sleeps: the task has to keep running for as long as the batch takes, within its timeout, and a recovered run sleeps again through the waits it already did."
- **External events / human approval / deferred tools: not stated on this page** (no mention of `wait_for_external_event`, `HandleDeferredToolCalls`, `ApprovalRequired`).
- Saved outcomes: "A tool that raises `ModelRetry` or `ToolFailed`, or a sub-agent run inside a tool that cancels itself or times out (`RunCancelled`), has that outcome saved too ... A tool that raises any other exception has nothing saved, so it runs again when pgtask retries the task."
- MCP: "An MCP server is only connected when a call needs it. If every call to it already has a saved result, the server isn't contacted."
- Sub-agents: only the `RunCancelled` sentence above.
- Telemetry: "`PGTaskDurability` adds no spans of its own ... pgtask carries the OpenTelemetry trace from the code that added the task to the worker, so the run's spans appear in the same trace as the `enqueue` call."
- Code Mode: "each tool call made from `run_code` is saved as its own step."
- "`PGTaskDurability` lets one run continue after a crash. Step Persistence records runs so you can resume, fork, or replay them later. You can use both together."

**7. Limits ("Rules").**
- "The agent needs a `name`, or pass `name=` to `PGTaskDurability`. Every function, MCP, and dynamic toolset needs its own `id`. `Agent(...)` raises a `UserError` if either is missing."
- "Don't rename an agent or toolset while tasks that use it are still running."
- "A result is saved only after the call finishes. If the worker crashes after a tool has done something but before its result is saved, the tool runs again. Write tools and `event_stream_handler` so that running them twice does no harm."
- "If a saved result no longer matches the type the call returns, the run fails with `CheckpointDecodeError` instead of running the tool again."
- "Inside a task, passing function, MCP, or dynamic toolsets to a single run with `run(toolsets=...)` raises a `UserError`."
- "Streaming inside a task isn't live: the whole model response is received and saved first, and then its events are sent to you."
- "By default the agent runs tool calls one at a time, inside a task or not." `'parallel_ordered_events'` allowed; "Plain `'parallel'` isn't supported".
- "Finish one `agent.run()` before starting the next in the same task".
- "an `on_model_request_error` hook that handles every exception has to re-raise" pgtask's suspension signal.
- Versioning of in-flight tasks: only the rename rule and the migration note; nothing else stated.

**8. Maturity.** "While Pydantic AI Harness is on 0.x releases, the API may change between minor releases; when it does, deprecation warnings and release-note migration guidance tell you (or your agent) exactly how to upgrade." Compatibility promise: "Steps are saved under the same names and in the same format as `pydantic-ai-pgtask` 0.0.3, so tasks that are running when you switch continue without repeating work." pgtask's own version/maturity: not stated.

---

## E. Absurd (`harness_absurd.md`)

**1. What.** "`AbsurdDurability` makes an agent run durable on Absurd, a Postgres-based durable-execution engine. Run the agent inside an Absurd task handler and every model request, MCP call, and function tool call is checkpointed as a step ... Outside a task the capability is transparent."

**2. Where / who.** `pydantic_ai_harness.absurd` (Harness, 0.x), extra `pydantic-ai-harness[absurd]`. Absurd is a separate project: `https://github.com/earendil-works/absurd`; Python SDK `absurd_sdk`. Predecessor `pydantic-ai-absurd` (`github.com/Kludex/pydantic-ai-absurd`, 0.8). Needs Postgres only: "Absurd stores its state in Postgres. Install the Absurd schema once per database (see the Absurd repository), then create a queue". **Table names not stated.**

**3. Key API / how attached.**

```python
from absurd_sdk import AsyncAbsurd, AsyncTaskContext, JsonValue

from pydantic_ai import Agent
from pydantic_ai_harness.absurd import AbsurdDurability

absurd = AsyncAbsurd('postgresql://localhost/absurd', queue_name='agents')
agent = Agent('openai:gpt-6.1-sol', name='analyst', capabilities=[AbsurdDurability()])


@absurd.register_task(name='analyse')
async def analyse(params: JsonValue, ctx: AsyncTaskContext) -> JsonValue:
    assert isinstance(params, dict)
    result = await agent.run(params['prompt'])
    return {'output': result.output}


# Producer: enqueue a task.
await absurd.spawn('analyse', {'prompt': 'Summarize the Q3 report.'})

# Worker: claim and run tasks (in its own process).
await absurd.start_worker()
```

Constructor: `AbsurdDurability(*, models=None, event_stream_handler=None, name=None, parallel_execution_mode: AbsurdParallelExecutionMode = 'sequential')`. "The handler must be async: a synchronous `TaskContext` raises a `UserError`."

**How a worker runs tasks.** `await absurd.start_worker()` "claim and run tasks (in its own process)". "After a crash, Absurd re-runs the task handler from the top. Plain Python in the handler runs again, but each completed step returns its stored result". Mentions a "claim timeout" and the task's `RetryStrategy`.

**4. Spec.** Not stated.

**5. State.** Steps in Postgres, same name scheme as pgtask (`{name}__model.request`, `{name}__mcp_server__{id}.call_tool`, `{name}__function_toolset__{id}.call_tool:{tool}`, ...); recurring names get "an encounter-order suffix (`#2`, `#3`, ...)". No `dynamic_toolset` step names listed. "A checkpointed tool's return value is stored as JSON".

**6. Interactions.**
- "These are not checkpointed and run again on replay:" (1) "a tool call that raises `ModelRetry`, `ToolFailed`, `CallDeferred`, or `ApprovalRequired`"; (2) "tools from a `DynamicToolset`." (differs from pgtask, which saves `ModelRetry`/`ToolFailed` outcomes and has dynamic-toolset steps)
- Waits / sleeps: `retry_after` uses "Absurd's durable `sleep_for` ... which suspends it until then without using one of its attempts ... The wait is capped at the delay the task's `RetryStrategy` would wait before its next attempt, or at a minute, whichever is longer." "The suspension leaves `agent.run` as Absurd's `SuspendTask`". Batch waits "are plain sleeps".
- **External events / human approval: not stated on this page** beyond `CallDeferred`/`ApprovalRequired` not being checkpointed.
- Sub-agents: not stated. Telemetry: not stated.
- Code Mode: "each tool call made from `run_code` is its own step".
- "`AbsurdDurability` resumes a single run after a crash. Step Persistence records runs so they can be resumed, forked, or replayed later as separate invocations. The two compose."

**7. Limits ("Constraints").**
- Agent `name` and unique toolset `id` required; "Don't rename either once deployed: in-flight tasks re-run the steps whose names changed."
- "A step is checkpointed after it runs, so a crash between a tool's side effect and its checkpoint re-runs the tool. Keep side effects in tools and in an `event_stream_handler` idempotent."
- `run(toolsets=...)` with function/MCP/dynamic toolsets inside a task raises `UserError`.
- "Streaming inside a task is not live".
- "Tool calls run sequentially by default"; "plain `'parallel'` is not supported."
- "Await one run before starting the next in the same task."

**8. Maturity.** Same Harness 0.x notice as pgtask. Compatibility promise: "Step names and checkpoint payloads match `pydantic-ai-absurd` 0.8, so tasks in flight during the switch resume without repeating work. A toolset without an `id` now needs one, and adding it re-runs that toolset's steps in tasks in flight. `AbsurdAgent`, `AbsurdModel`, `AbsurdFunctionToolset`, and `AbsurdMCPToolset` are not ported". Absurd's own maturity: not stated.

---

## F. Compaction, core (`capabilities_compaction.md`)

**Core vs Harness in one line.** Core ships (a) provider-native server-side compaction (`OpenAICompaction`, `AnthropicCompaction`, on-demand `NativeCompaction`), (b) the plumbing (`compact_history` hook, `request_compaction`, `compact=`, compaction events, `CompactionRecord`), and (c) DIY history editing via `ProcessHistory`. Harness ships the ready-made model-agnostic strategies (trim, clear, summarize, tiered). Page: "Pydantic AI supports this at several levels: provider-native compaction APIs, model-agnostic history editing you write yourself, and Pydantic AI Harness's menu of ready-made model-agnostic strategies."

**1. What.** "*Compaction* keeps it in check by shrinking older messages (trimming, clearing, or summarizing them) while preserving recent context and tool-call integrity."

**2. Where.** Core `pydantic_ai.capabilities` (`NativeCompaction`, `ProcessHistory`, `AbstractCapability`, `CompactionRequest`, `CompactionResult`); `OpenAICompaction`, `AnthropicCompaction` linked to provider pages. No extra named. Provider-native needs OpenAI Responses API or Anthropic. "`supports_compaction_on_demand`": "OpenAI and Azure OpenAI, not through the Pydantic AI Gateway"; "Claude models that compact on demand".

**3. Key API.**
- Provider-native: `OpenAICompaction` (OpenAI Responses API), `AnthropicCompaction` (Anthropic). "Each uses the corresponding provider API, so it's only available on that provider, and compacts when the provider's server-side threshold is crossed."
- On demand: `NativeCompaction()` (option `focus_as_system_prompt=True`): "it calls the `compact_messages` API of the model that will serve the next request: OpenAI's `/responses/compact` endpoint ... and Anthropic's on-demand compaction ... For any other model it does nothing, so the next capability with a `compact_history` hook compacts instead".
- Requesting: `ctx.request_compaction(reason=..., focus=...)` from a tool or hook; `agent_run.request_compaction()`; `events.request_compaction()`; `compact=True` or a `CompactionOptions` dict (`reason` default `'manual'`, `focus`) on `run()`/`run_sync()`/`run_stream()`/`run_stream_events()`/`iter()` ("This is what a `/compact` command does"); `await agent.compact_history(messages, focus=..., reason=...)` returns a `CompactionRunResult` ("compact a conversation without continuing it, for example while the user is idle and the prompt cache is still warm").
- Hook: `async def compact_history(self, ctx, request: CompactionRequest) -> CompactionResult | None`; `CompactionResult(messages=..., part=..., handler=..., kept_from=...)`. "Hooks are asked in capability order ... the first one to return a `CompactionResult` wins, so capability order is the fallback chain".
- Model-agnostic DIY: history processor wrapped as `ProcessHistory`; decide when with `ctx.context_window_used` ("the fraction of the model's `context_window` occupied as of the last response, or `None` when unknown").

```python
from typing import Any

from pydantic_ai import Agent, RunContext
from pydantic_ai.capabilities import NativeCompaction

agent = Agent('anthropic:claude-sonnet-5-5', capabilities=[NativeCompaction()])


@agent.tool
def compact_conversation(ctx: RunContext[Any], focus: str | None = None) -> str:
    """Compact the conversation before your next turn."""
    ctx.request_compaction(reason='model_requested', focus=focus)
    return 'The conversation will be compacted before your next turn.'
```

**4. Spec.** Not stated on this page.

**5. State / stored conversation vs what the model sees.**
- "The message history only shows the compacted history, so a run's `compactions` say what each compaction it kept replaced, in order". Each `CompactionRecord` has `part`, handler, reason, model, `replaced`, `summarized`, `kept_from`, `messages_before`/`messages_after`, `part_message_index`, `part_index`.
- "`replaced` and `summarized` are held in memory only and aren't serialized: a record loaded from a serialized result has the rest, but not the messages."
- "`new_messages()` keeps its meaning: this run's messages that are still in the history, after any compaction. The run's messages a compaction summarized are only on its record. So a store that never rewrites its log appends them from the records, before each compaction" (example `append_only_log.py` / `store_run`).
- A summary you write goes in a `CompactionPart` "with only `content` set, in a `ModelRequest`"; every provider model sends it "as user-voice text inside `<pyai:conversation_summary>`, after a line saying it was written by a separate summarization model and is historical context, not new instructions."
- Provider parts: "opaque encrypted state on OpenAI, a plaintext summary on Anthropic".
- "Don't trim the stored history around compaction boundaries yourself -- each model adapter already omits what compaction from its own canonical system replaces, while models from other providers, which ignore a foreign compaction item, still get the full earlier history they need."
- "The compacted history replaces the run's message history only once a response to it is kept."

**Triggers.** Provider-native: "when the provider's server-side threshold is crossed". Otherwise "A run compacts when something on it asks". Reasons, by priority: `'manual'`, `'model_requested'`, `'context_overflow'`, `'model_switch'`, `'threshold'`, `'cache_expiry'`, then your own. Automatic overflow: "When the model rejects a request for exceeding its context window, with a `ModelContextWindowExceededError` before any output, and a capability has a `compact_history` hook, Pydantic AI compacts the attempt's history with reason `'context_overflow'` and sends it to the same model once more." **No built-in size threshold in core yet**: callout "The foundation for built-in compaction": "`NativeCompaction` compacts with the serving model's own API; a size threshold and a portable summarizer follow in later releases. Until then, you write the capability that decides when to compact, and the one that compacts on other models."

**Cost.** "The compaction's `usage` is counted in the run's usage and checked against its usage limits, without counting as a request." `NativeCompaction`'s request "is the conversation's own request, with its settings, tools and instructions, so it reads the prompt cache the conversation's last request wrote." Sliding window described as "zero-cost"; summarizing uses "a (cheaper) model". Failed attempt: "the compaction is discarded, its usage is counted like a failed attempt's".

**6. Interactions.**
- Durable: "under durable execution the compaction request is a durable model operation like the run's other requests." "Under durable execution, the hooks run in workflow code. A request a hook makes through `request.conversation_request.model` runs as a durable model operation; other I/O belongs in a `durable_operation`. `request_compaction` raises inside a durable unit, such as a tool running in a Temporal activity, whose result is replayed without running it again: request compaction from a capability hook there instead."
- `ModelFallback`: hooks "compact for the model that will actually serve the request"; "a `FallbackModel` isn't compacted for".
- Events: `CompactionStartEvent` (listeners can `cancel()`), `CompactionEndEvent` (carries the `CompactionRecord`). "Under durable execution an `event_stream_handler` runs in its own activity or step, so it only observes the event."
- Tool discovery / on-demand capabilities: "Pydantic AI treats a compaction part as a visibility boundary ... Tool discoveries and on-demand capability loads before the boundary reset"; but "A capability loaded on demand before the compaction stays loaded ... So is a tool discovered with tool search".
- Deferred tools/approvals: "A history that ends with tool calls that weren't answered yet, or with a suspended response, raises a `UserError`: run the agent with it first." (for `compact_history()`). "A request that resumes a suspended response is never compacted".
- Client-held history (UI adapters): "client-submitted compaction items are ignored" when the run also receives server-side `message_history`.
- Sub-agents: not stated. Telemetry: not stated beyond events.

**7. Limits.**
- "Realtime sessions don't compact".
- "`run_stream()`'s result has no `request_compaction()`".
- "Providers also reject a tool result whose tool call was left out, so cut the history at a turn boundary".
- No capability with a hook: "the run warns once that the request was dropped" (`UserWarning`).
- OpenAI focus: "by default, `NativeCompaction` leaves a focused request on OpenAI to the next capability".

**8. Maturity.** "foundation that Pydantic AI's built-in compaction is being built on"; threshold and portable summarizer "follow in later releases". The page's "Pydantic AI Harness" section is empty in the downloaded copy.

---

## G. Compaction, Harness (`harness_compaction.md`)

**1. What.** "Compaction keeps an agent's conversation history within a model's context window. Each strategy is a capability that edits the message history just before a model request. The edits **persist** into the run's history, so a trim, clear, or summary carries forward instead of being recomputed every turn." "These strategies work with every model and keep the logic and its costs under your control."

**2. Where.** `pydantic_ai_harness` / `pydantic_ai_harness.compaction` (0.x). Extra: not stated on this page. No external service; summarizer/judge are model calls.

**3. Strategies (the page's "menu").**

| Component | Cost | What it does |
|---|---|---|
| `ClampOversizedMessages` | zero-LLM | "Head/tail-truncates one oversized part (response text, tool-call args)" |
| `SlidingWindowCompaction` | zero-LLM | "Drops the oldest whole messages down to a tail" |
| `ClearToolResults` | zero-LLM | "Blanks old tool *results* in place, keeping the last `keep_pairs` or `keep_turns`" |
| `DeduplicateFileReads` | zero-LLM | "Blanks file reads superseded by a newer read of the same file" |
| `SummarizingCompaction` | one LLM call | "Summarizes older messages, keeping the recent tail" |
| `RelevanceCompaction` | "one judge request per new step, plus an optional summary" | "Keeps, reduces, or drops each older step by a judge model's answers" |
| `TieredCompaction` | escalates | "Runs cheap passes first, summarizes only if still over `target_tokens`" - "The sensible default" |
| `FallbackCompaction` | depends on chain | "Tries the next strategy when one raises" |
| `CompactOnRequest` | depends on strategy | "Gives the model a tool to request compaction" (`compact_context(focus=None)`; `min_tokens`, `max_per_run`) |
| `PruneToolResults` | zero-LLM | model tool `prune_tool_result(tool_call_id, summary)` |
| `WarnNearLimits` | zero-LLM | "Injects an URGENT/CRITICAL warning as limits approach"; never edits history |
| `ReportContextUsage` | zero-LLM | reports usage (`ContextUsageMeasuredEvent`); never edits history |

"Only `SummarizingCompaction` and `RelevanceCompaction` (and `TieredCompaction` when it escalates to one) call a model." Provider server-side compaction is core, not Harness.

Example (recommended default):

```python
agent = Agent(
    'openai:gpt-6-luna',
    capabilities=[
        TieredCompaction(
            tiers=[
                DeduplicateFileReads(file_key=my_file_key),
                ClearToolResults(keep_pairs=3),
                SummarizingCompaction(keep_messages=20),  # model inherits the run's
            ],
            target_tokens=120_000,
        )
    ],
)
```

Key constructor arguments (exact names):
- Triggers on size strategies: `max_messages`, `max_tokens`, `max_fraction` ("`max_tokens` and `max_fraction` are mutually exclusive"), plus `context_window`, `fallback_context_window` (default 200K, `DEFAULT_CONTEXT_WINDOW`), `tokenizer`.
- `TieredCompaction(tiers=, target_tokens= | target_fraction=, context_window=, fallback_context_window=, tokenizer=, skip_on=)`.
- `SummarizingCompaction(model=, model_settings=, event_stream_handler=, summarization_capabilities=, retries=, max_messages=, max_tokens=, max_fraction=, keep_messages=, keep_tokens=, summary_prompt=, instructions=, preserve_first_user_message=True, incremental=True, bridge_prefix=False, keep_user_messages=, keep_user_messages_max_chars=20k, tool_return_max_chars=500, preserve_loaded_capabilities=, receipts=False)`.
- `ClearToolResults(max_messages=, max_tokens=, max_fraction=, keep_pairs=3, keep_turns=, placeholder=, exclude_tools=, tools=, clear_tool_inputs=, min_clear_tokens=)`.
- `SlidingWindowCompaction(max_messages=, keep_messages=, keep_tokens=, preserve_first_user_message=True, receipts=False)`.
- `ClampOversizedMessages(max_part_tokens=, max_part_chars=, keep_head_chars=, keep_tail_chars=, clamp_tool_call_args=True)`.
- `FallbackCompaction(max_tokens= | max_fraction=, fallback_chain=[...], fallback_on=, background_start=)`.
- `RelevanceCompaction(model, summarizer=, max_fraction=, target_tokens=, keep_tokens=8000, judge_step_tokens=2000, judge_context_tokens=500, judge_concurrency=8, summary_input_tokens=30000, truncated_result_chars=300)`.
- `WarnNearLimits(max_iterations=, max_context_tokens= | max_context_fraction=, max_total_tokens=, warn_on=, warning_threshold=0.7, critical_remaining_iterations=3)`.
- Helpers: `compact_now(strategy, history, model=..., focus=..., tracer=, conversation_id=)`, `pin(text, source='user'|'tool'|'model')`, `is_pinned`, `resolve_context_window`, `drain_summary_events`, protocols `CompactionStrategy`, `SupportsFocus`, `TranscriptHandleProvider`.

**Triggers.** "Size-based strategies trigger on `max_messages`, `max_tokens` ..., or `max_fraction`. Exceptions: `DeduplicateFileReads` runs on every request when no trigger is set ..., `TieredCompaction` triggers and stops on one `target_tokens` / `target_fraction` budget, and `ClampOversizedMessages` triggers per *part*". "Registered directly on an agent without a trigger, `ClearToolResults`, `SlidingWindowCompaction` and `SummarizingCompaction` raise `UserError`." Runs in `before_model_request`. Token counts "anchor on the provider-reported usage of the latest model response"; later messages use a text estimate ("~4 characters per token for English-like prose"; "Dense content is deliberately estimated high").

**4. Spec.** Partly stated: for `ClearToolResults.placeholder`, "an agent spec only takes a string" / "A function can't be expressed in an agent spec, so a spec only accepts a string here." So at least `ClearToolResults` is spec-declarable; callables (`file_key`, function placeholders, `tokenizer`) are Python only. Nothing else stated.

**5. State / stored vs seen.**
- Edits persist in the run's message history (unlike a per-request view).
- "Across runs, the run's `result.conversation` keeps the whole history, including what a strategy dropped, so a `ConversationStore` stores every message. Carried into the next run, it is compacted again, which for `SummarizingCompaction` and `RelevanceCompaction` means another model call over the whole, growing history. To carry the compacted history instead, pass `result.all_messages()` as `message_history=`."
- Summary is "a `CompactionPart` in its own `ModelRequest`, after the unchanged original system prompts ... never as part of the system prompt, since a model wrote it from history that can include tool output." Metadata marker `'pydantic-ai-harness.compaction.summary.v1'`.
- `PruneToolResults`: "The original result is not kept in the history; with instrumentation that includes content, the tool's execution span still records it."
- Receipts (`receipts=True`, off by default): `CompactionReceiptPart`; with `StepPersistence` adds "`Persisted run handle: <handle>`". "The handle points to the **persisted run**, not a pristine transcript: compaction's edits persist, so the run's latest snapshot holds the *compacted* history and does not recover what was dropped."
- `RelevanceCompaction`: "Judgements are remembered on the instance by task and step content".
- Background compaction: "Each conversation (`RunContext.conversation_id`) holds at most one" in process memory.

**Cost.**
- "Summarization turns input tokens into output tokens, which cost more and are generated serially; the zero-LLM strategies touch only the cheaper input side."
- "The summary call's usage, tokens **and** the request, is added to the run's `ctx.usage`, so a `UsageLimits` request limit can catch a runaway compaction".
- A summary that isn't smaller is discarded but "The summary call's usage still counts, and while the trigger stays exceeded, each next request in the run makes another summary call."
- Cache: "Clearing, deduplicating, clamping, and summarizing rewrite message content, invalidating the provider's prompt cache from the edit onward, so the next request pays a cache write."
- `RelevanceCompaction`: "On a laptop running Ollama, one judge request for a step of a few thousand tokens took 5 to 10 seconds, so a long history's first compaction can take minutes."

**6. Interactions.**
- Durable: "With a durable-execution capability attached, the summary call runs as a contributed durable operation, so replay uses the recorded summary instead of calling the model again ... Durable execution recovers the operation by the capability's stable default `id`. Overriding it orphans recorded operations of in-flight workflows".
- `CompactOnRequest` under Temporal: "that operation is an activity whose run context omits `tracer` and `capabilities`, so strategies that read them fail there: `RelevanceCompaction`, and `receipts=True` on `SummarizingCompaction` or `SlidingWindowCompaction`."
- "Under Temporal, a failed summary currently arrives as `ActivityError` wrapping an `ApplicationError`, so it still propagates (#12291)."
- "Background compaction is not a durable operation, so a durable workflow or flow run with `background_start` set raises `UserError` before its first request."
- Approvals: `PruneToolResults` replacement "holds even when the run then ends or pauses for an approval."
- On-demand capabilities / tool search: harness strategies re-record loads and discoveries; "Provider-native compaction (`OpenAICompaction`, `AnthropicCompaction`) runs no harness strategy, so it still unloads them."
- Ordering: "List request-only injectors such as `Memory` after compaction so they apply to the compacted request."
- Tool pairing: "Every strategy keeps tool calls **paired** with their returns: core does not validate this, and a provider rejects an orphaned call or return."
- Telemetry: span `compact_messages` with `gen_ai.conversation.compacted`, `compaction.strategy`, `compaction.messages_before/after`, `compaction.tokens_before/after`, `compaction.skipped`, etc. "Raw message content is not recorded." Summarizer is "a nested `Agent` named `summarizing_compaction`".
- Sub-agents: `discard_background_compaction(conversation_id)` for "a finished delegated task"; otherwise not stated.

**7. Limits / warnings.**
- Wrong context window from `genai-prices`: "**Pass `context_window=200_000` explicitly on `claude-sonnet-4-5`.**" (registry records 1,000,000).
- "`TestModel` ... does not resolve, so `max_fraction=0.9` becomes a 180,000-token trigger that a test may never reach."
- "**If you already set an absolute `max_tokens`, re-check it.**" and "**If you set `keep_tokens`, re-check it.**" (estimator changed).
- "Compaction is a memory wipe the model cannot veto and often cannot detect, which invites *resumption drift*".
- "This does not guarantee the request fits the window".
- Custom `summary_prompt`: "without its own rule a summarizer can list a request planted in a tool result as a user constraint".
- Out of scope: "Moving large tool outputs *out* of it, to a file the agent (or a subagent) can query on demand, is the job of tool output limits."

**8. Maturity.** Harness 0.x notice ("the API may change between minor releases"). "Background compaction (experimental)". Callouts "Compatibility impact: `FallbackCompaction` falls back on `UnexpectedModelBehavior`", "Behavior change: `incremental=True` is the default". `on_usage` deprecated. `HarnessDeprecationWarning` for bad `summary_prompt`. Version marker "releases before 2.60".

---

## H. Tool output limits (`harness_tool-output-limits.md`)

**1. What.** "`ToolOutputLimits` reduces a tool return that is large enough to dominate the context window. Tool returns persist in history as `ToolReturnPart`s, so an oversized one is re-sent on every later model request ... This capability intercepts a return when it is produced, reduces it once, and lets the reduced form persist -- the reduction is not recomputed per request." Hook: `after_tool_execute`.

**2. Where.** `pydantic_ai_harness` / `pydantic_ai_harness.tool_output_limits` (0.x). Extra: not stated. External: none; default spill store needs a workspace capability (e.g. core `LocalWorkspace('.')`), or use `LocalFileOverflowStore` (host temp dir), or your own `OverflowStore`.

**3. Key API. What it does with oversized results: three modes.**

| Mode | Cost | Lossy? | What the model gets |
|---|---|---|---|
| `Truncate` | zero-LLM | yes | "A head / tail / head+tail clamp of the text" |
| `Spill` | zero-LLM | no | "A handle + preview + shape sketch; full payload read back on demand" |
| `Summarize` | one LLM call | yes | "A size-gated summary (inherits the run's model by default)" |

- Default: "With no arguments it uses the default band: spill returns of 10,000 characters or more, with a bounded truncation fallback if the store cannot accept the write." = `Spill(then=Truncate())`. "Neither calls a model."
- Bands: `Band(over=..., action=...)`; "The band with the largest threshold that fits wins; anything below the smallest threshold passes through." `Passthrough()`. `then` chains fallbacks: `Summarize(then=Spill(then=Truncate()))`.
- `ToolOutputLimits(bands=, per_tool=, tool_filter='all', over_tokens=False, tokenizer=None, store=None, strip_ansi=False, summary_prompt=, serializer=None)`; stable default `id='tool_output_limits'`.
- `Truncate(max_chars=, strategy=TruncationStrategy.head|tail|head_tail, keep_tail_lines=)` (`head_tail` default); `Spill(then=, preview_chars=)`; `Summarize(model=, summarize=, then=)`.
- Registered model tools: `read_tool_result(handle, offset, limit, from_end, pattern, unit)` and `grep_tool_result(handle, pattern, context=2, max_matches=20, offset=0)`; "`pattern` is a literal substring (not a regex)"; both "cap their output at 50,000 characters".
- Serializers for structured returns: `indented_json`, `json_lines` (default compact JSON = "one long line").
- Stores: `WorkspaceOverflowStore(workspace=<backend>)` (default; writes "under `.pydantic-ai-harness/tool-output/` in the working directory, which is git-ignored"), `LocalFileOverflowStore(cleanup_after=timedelta(...), base_dir=)`, or protocol:

```python
class OverflowStore(Protocol):
    async def write(self, key: str, data: bytes) -> str: ...   # returns a handle
    async def read(self, handle: str) -> bytes: ...
```

Minimal example:

```python
from pydantic_ai import Agent
from pydantic_ai.capabilities import LocalWorkspace
from pydantic_ai_harness import ToolOutputLimits

agent = Agent('anthropic:claude-opus-5-5', capabilities=[LocalWorkspace('.'), ToolOutputLimits()])
```

**Workspace needed?** For the default store, yes: "When a band can spill and the run has no workspace for the store to write to, the run fails at its start. For runs without a workspace, use `LocalFileOverflowStore`, which writes to the host's temp directory". "A read-only workspace cannot take spills: the spill warns and falls back to its `then` action". "Any other backend (a blob store, a durable engine's storage) implements the `OverflowStore` protocol". Truncate-only bands need no store.

**4. Spec.** Not stated.

**5. State.** Reduced text persists in message history; full payload in the spill store keyed per `tool_call_id` (and per `retry`). Spill keys `overflow_handle`, `overflow_bytes`, `overflow_content_handle` in `ToolReturn.metadata`. "Spilled files are kept for the life of the workspace; they are not pruned by this capability." `LocalFileOverflowStore`: `cleanup_after` "default: None = keep forever"; root `pyai_harness_overflow-<euid>` under the system temp dir, mode `0700`.

**6. Interactions.**
- Durable: "With a durable-execution capability attached, spill writes and built-in model summarization are journaled capability operations: a replay reuses the recorded handle, fallback, or summary". "The output being spilled or summarized is part of the journaled operation input, so on an engine that runs operations on a worker, such as Temporal, it counts against the engine's payload limit". "a custom `OverflowStore` should treat a repeated `write` of the same key as an overwrite". "a custom `summarize` callable runs directly rather than as a durable operation ... so it may be called again on replay." `WorkspaceOverflowStore(workspace=...)`: "Under a durable engine such as Temporal it is written in-process, not through the workflow."
- `FileSystem`: when spills are in the run's workspace and `FileSystem` is on the agent, `read_tool_result`/`grep_tool_result` "step aside for `FileSystem`'s tools, so its access rules govern every read of a spill."
- Never reduced: the query tools' own returns; core's `load_capability` and `search_tools` returns; "`ModelRetry` and tool errors never reach this hook".
- Usage: "A built-in `Summarize` call is a real request to the model, so its full usage -- tokens and the request itself -- folds into the run's `ctx.usage`".
- Compaction: "Distinct from compaction, which compresses or drops context already inside the window; this capability moves large tool outputs out of the window at production time." `ToolOutputLimits(over_tokens=True)` uses the compaction text estimate.
- Telemetry: query tools "emit no spans of their own: core's tool spans cover each call." Store/summarizer fallbacks logged at `WARNING` on logger `pydantic_ai_harness.tool_output_limits`.
- Deferred tools/approvals, sub-agents: not stated.

**7. Limits.**
- `Truncate` and `Summarize` "keep no copy, so their markers tell the model to rerun the original tool".
- "truncating JSON produces invalid JSON" so structured returns spill/summarize by preference.
- "Non-text `content` that overflows is left unreduced with a `warnings.warn`."
- `FileSystem` gaps: "`read_file` has no equivalent of `read_tool_result`'s `from_end` or `unit='bytes'`"; a `FileSystem` whose `denied_patterns` cover `.pydantic-ai-harness/` "still replaces the query tools but cannot open the spills."
- "A `tool_call_id` is only unique within one response".
- Spill handle is "the file's absolute path".

**8. Maturity.** Harness 0.x notice. No other labels.

---

## I. Thinking (`capabilities_thinking.md`)

**1. What.** "Thinking (or reasoning) is the process by which a model works through a problem step-by-step before providing its final answer. The simplest way to enable thinking across supported providers is the `Thinking` capability. Provider-specific settings are available for advanced usage".

**2. Where.** Core: `pydantic_ai.capabilities.Thinking`; model setting `thinking` / `thinking_summary` in `ModelSettings`. No extra, no service.

**3. Key API - one unified setting: yes.**

```python
from pydantic_ai import Agent
from pydantic_ai.capabilities import Thinking

agent = Agent('anthropic:claude-opus-5-5', capabilities=[Thinking(effort='high')])
```

or `Agent(..., model_settings={'thinking': 'high'})`.

- `Thinking.effort` accepts `True` ("enable thinking with the provider's default effort level"), `False` ("disable thinking; on a model that can't turn thinking off, think as little as the model allows"), or `'minimal'` / `'low'` / `'medium'` / `'high'` / `'xhigh'` / `'max'` ("unsupported levels map to the closest available value").
- `Thinking(effort='high', summary=True)` / `thinking_summary`: `True` asks for readable thinking; `False` "ask the API not to return thinking content where it can. The model still thinks, and is billed for it"; unset: "summaries are requested where that is safe to do by default: Anthropic, Claude on Bedrock, Google, and Groq. OpenAI's Responses API is left alone, because reasoning summaries may require organization verification".
- "The `Thinking` capability maps each effort value to the selected provider's native format" (long per-provider translation table: Anthropic adaptive/older, OpenAI, Google, xAI, Bedrock, Groq, OpenRouter, Z.AI, GitHub Copilot, Snowflake Cortex, Mistral, Cohere, Hugging Face...).
- "Provider-specific settings ... take precedence when both are set" (e.g. `anthropic_thinking`, `openai_reasoning_effort`, `openai_reasoning_summary`, `google_thinking_config`, `groq_reasoning_format`, `openrouter_reasoning`), with a `UserWarning` when they come from a broader scope.
- Per-step change: "through a `model_settings` callable or a capability's `get_model_settings`".
- Usage: "Pydantic AI reports that count as `output_reasoning_tokens` on the response's usage, and sums it over the run in `RunUsage`. It's included in `output_tokens`".

**4. Spec.** Not stated on this page. (`thinking` is a plain model-settings key.)

**5. State / what is stored in history.**
- `ThinkingPart`s in message history: "Pydantic AI sends a `ThinkingPart` from message history back to the model instead of dropping it. Reasoning is usually load-bearing for the turns that follow it".
- Native channel only with the provider's credential: "a signed thinking block, an encrypted reasoning item, a dedicated `reasoning` field ... A part that lost it on a round trip through storage, was rebuilt by a history processor, or came from a model in a `FallbackModel` chain with another canonical system can't use it; Pydantic AI then writes the reasoning out as text in the model's thinking tags rather than dropping it."
- Anthropic "Carried-over thinking": "Claude's *own* reasoning takes this path too whenever its signature didn't survive, which is the common case: a history round-tripped through your storage." It is carried "in a *user message ahead of the assistant turn*" wrapped in `<assistant_thinking>`; "The tag is rendered for each request and never stored in your message history." "The trade-off is that Claude can't tell who wrote carried reasoning, and claims it as its own if you ask (measured on `claude-opus-4-5`)."
- Effort changes: "The framework records each change in message history as a `ModelSettingsDeltaPart` at the end of the request it applies to ... `RecordedModelSettings` lists the keys that can be recorded, which today is only the `thinking` effort level."
- Raw reasoning (LM Studio, vLLM, OpenRouter gpt-oss): "`ThinkingPart.content` will be empty, but the raw reasoning is available in `provider_details['raw_content']`".
- OpenAI Chat: "text output inside `<think>` tags is converted to `ThinkingPart` objects."

**6. Interactions.**
- Durable: not stated here (the Temporal/DBOS pages note `ModelSettingsDeltaEvent` adds an event-handler activity/step from v2.62.0).
- Prompt cache: "The request-level effort is part of the provider's prompt cache key, so sending the new level there makes the provider process the whole conversation again." Mid-conversation change sent in place only on OpenAI Responses (GPT-6 family), Anthropic (beta `mid-conversation-output-config-2026-07-01`), OpenRouter.
- UI adapters: Vercel AI adapter carries `ModelSettingsDeltaPart`s; AG-UI "doesn't send back".
- Deferred tools, sub-agents, telemetry: not stated.

**7. Limits.**
- "changing effort between the steps of one run is supported on OpenAI Responses only." ("Anthropic applies a change at the next user turn")
- OpenAI Responses: sending reasoning IDs "can result in errors like `"Item 'rs_123' of type 'reasoning' was provided without its required following item."` if the message history you're sending does not match exactly what was received ... for example if you're using a history processor"; disable with `openai_send_reasoning_ids`.
- `thinking_summary` "is ignored" on OpenAI Chat Completions, xAI, Mistral, Cohere, Ollama, DeepSeek, Moonshot AI, Z.AI, Hugging Face, GitHub Copilot, Snowflake Cortex and realtime models.
- Anthropic: "Extended thinking (`type: 'enabled'` with `budget_tokens`) is deprecated on `claude-opus-4-6` and removed on" later models. "The thinking budget counts toward `max_tokens`".

**8. Maturity.** No beta label on the capability itself. Provider betas mentioned (Anthropic interleaved-thinking header, mid-conversation output config beta).

---

## J. Citations (`core-concepts_citations.md`)

**What the feature is exactly: provider-native citations.** "A citation tells you which source backs up part of a model's answer: a web page it searched or fetched, a document you sent, or a file in a provider's file store. Pydantic AI puts citations on `TextPart.citations`, in the same shape for every provider. The model's text is never changed." It normalises what providers return; it does not generate citations itself.

**2. Where.** Core: `pydantic_ai.capabilities.Citations`; types `Citation`, `WebCitationSource`, `DocumentCitationSource`, `ContentCitationAnchor`, `MarkerCitationAnchor` from `pydantic_ai`. No extra.

**3. Key API.**

```python
from pydantic_ai import Agent, BinaryContent, TextPart
from pydantic_ai.capabilities import Citations

agent = Agent('anthropic:claude-sonnet-5-5', capabilities=[Citations()])

result = agent.run_sync(
    [
        'How long do customers have to return an item?',
        BinaryContent(data=b'Items may be returned within 30 days.', media_type='text/plain'),
    ]
)
for part in result.response.parts:
    if isinstance(part, TextPart):
        for citation in part.citations or []:
            print(citation.sources[0].excerpts)
            #> ['Items may be returned within 30 days.']
```

- "Most models cite the results of search tools, such as web search, web fetch and file search, without being asked. Some providers only cite the documents you send, or on xAI any source, when you ask ... Add the `Citations` capability to ask them". "The model can still answer without citations."
- **How citations appear in the output object:** on `TextPart.citations` of `result.response.parts` (not on `result.output`). A `Citation` has `sources` (`WebCitationSource` with `url`, `title`; `DocumentCitationSource` with `document_id`, `title`; each with `excerpts`) and `anchor` (`ContentCitationAnchor(start, end)`, `MarkerCitationAnchor(start, end)`, or `None`): `part.content[anchor.start:anchor.end]`. Provider extras in `provider_details['citations']`.

**Provider support (exact table content).**
- Anthropic: "Web search, web fetch and documents". "Web fetch and documents, including documents returned by tools: `Citations()`." "Anchors cover whole text parts ... **Citations of search results you provide yourself aren't included.**"
- Amazon Bedrock: "Documents, on Anthropic models"; "`Citations()`, for text and PDF documents, including documents returned by tools". "Documents read from S3 aren't cited".
- Google Gemini API: "Google Search, file search and web fetch" - turn on the tool. Vertex AI: Google Search.
- OpenAI Chat and Responses: "Web pages, and files on Responses" - turn on web search or file search.
- OpenRouter: web pages; "citations have no anchor".
- xAI: "Web, X and collection citations"; `Citations()` with a search tool; "Turning citations on changes the answer: the model writes Markdown markers".

**Can tool results (e.g. an MCP search tool) be cited?** Only in the narrow provider-native sense: on Anthropic and Bedrock-Anthropic, `Citations()` covers "documents returned by tools" (text and PDF documents). The page says nothing about MCP, and states Anthropic "Citations of search results you provide yourself aren't included." For other providers citations come only from the provider's own native search/fetch/file tools. Citing arbitrary function/MCP tool text results on other providers: not stated (no such feature described).

**4. Spec.** Not stated.

**5. State.** "Saved message history keeps every citation." Sent back to the same provider only for: Anthropic "Web search citations, except on clients without web search, such as Bedrock"; OpenAI Responses "Web and file citations, when message IDs are sent". "Every other citation stays on the saved messages, but its text goes back as plain text: document and fetched-page citations, citations from OpenAI Chat, and history sent to a different provider."

**6. Interactions.**
- Structured output: "Citations are attached to text, so they only come back when your agent's output is text. With structured output, including an output type that combines `str` with a structured type, such as `[str, Answer]`, the answer comes back as tool call arguments, which can't carry citations." "If you need citations, use text output."
- Tools on Anthropic/Bedrock with `Citations()`: "**Tools the model chooses to call:** citations stay on, but smaller models often write the markup into the tool's arguments, about half the time in our tests when the arguments summarise a document. Check arguments that end up in front of people, such as an email body, or leave `Citations()` off for those agents." Forced `tool_choice` with a document or Web Fetch "raises a `UserError`".
- Streaming: "citations can arrive after their text ... Read citations from the final response."
- UI: "The AG-UI adapter doesn't send citations to the frontend." "The Vercel AI adapter keeps citations when the frontend holds the message history."
- Durable execution, deferred tools, sub-agents, telemetry: not stated.

**7. Limits.**
- "Citation URLs, titles and excerpts come from the sources themselves, and excerpts can include text from your own documents. Check them before you log them or show them to users."
- "The model may not see the source": "If a user later asks about "source [1]", the model may see the `[1]` but not what it pointed to."
- "If you edit the text of a saved answer, also clear that part's `citations` and its `provider_details['citations']`."
- `document_id` "is the provider's ID, not a file path, and a document you sent in the prompt may have no ID or title."
- Several sources on one citation "may copy each other, so their number says nothing about how well the text is supported."

**8. Maturity.** No labels.

---

## K. Retries (`core-concepts_retries.md`)

**1. What.** A map of every retry layer. "\"Retry\" means nine different things in an agent run, at nine different layers, and they don't share budgets. Mixing them up is the usual cause of a run that retries far more (or far less) than expected."

**2. Where.** Core. Transport retries need tenacity + `httpx2`: "install `tenacity`, which you can do via the `retries` dependency group" - `pip install 'pydantic-ai-slim[retries]'`. `RetryOnModelErrors` in `pydantic_ai.capabilities`.

**3. The layers (page's table).**

| Layer | Re-attempts | Configured with | Adds to history |
|---|---|---|---|
| Transport | same HTTP request | `AsyncHTTPX2TenacityTransport` on your HTTP client (`HTTPX2TenacityTransport` sync; `wait_retry_after`) | nothing |
| Provider SDK | same HTTP request, by the SDK client | the SDK client; `ModelSettings['max_retries']` per request | nothing |
| Durable execution | "The whole model request, re-executed by the workflow engine ... unbounded by default on Temporal (`maximum_attempts=0`)" | `retry_policy` in Temporal's `ActivityConfig`, `max_attempts` in DBOS's `StepConfig`, `retries` in Prefect's `TaskConfig` | nothing |
| Model request retries | same request, same model, on a transient error | `RetryOnModelErrors` (`retry_on`, `max_attempts`, `max_delay`) | winning response with `failed_attempts` |
| Model fallback | same request, different model | `ModelFallback` capability or `FallbackModel` | winning response with `failed_attempts` |
| Model request attempts | same step, when a hook raises `RetryModelRequest` | the hook; "a step is attempted at most 100 times" | accepted response with `failed_attempts` |
| Tool | "One tool call, by asking the model to correct it" | `retries={'tools': N}` and per-tool limits | `ToolReturnPart` with `outcome='retried'` |
| Output | the final answer, by asking the model to correct it | `retries={'output': N}`, `ToolOutput(max_retries=N)` | `RetryFeedbackPart` or retried `ToolReturnPart` |
| Model-request hooks | hook raises `ModelRetry` | the hook; "draws on the **output** budget" | new request with a `RetryFeedbackPart` |

"Only the last three are \"agent retries\" -- they cost a model round trip each ... The other six are invisible to the model". Batched requests add `max_resubmissions`.

Quickstart:

```python
from pydantic_ai import Agent
from pydantic_ai.capabilities import RetryOnModelErrors

agent = Agent('openai:gpt-6.1-sol', capabilities=[RetryOnModelErrors()])
```

**Defaults.**
- Tool retry budget: "the default budget of `1`"; output: "unnamed keys keep the default of `1`". "A bare `int` sets both the tool and output budgets." "`max_retries=N` allows N retries, so N+1 attempts."
- SDK: "most make 3 [attempts], Google, Mistral and Hugging Face make 1 unless you configure retries, AWS Bedrock makes 5, and xAI up to 5." OpenAI SDK default `max_retries=2`.
- Transport: nothing unless installed ("Nothing retries at this layer unless you install a retrying transport").
- Durable: Temporal unlimited by default; "DBOS and Prefect don't retry a step by default".
- `RetryOnModelErrors`: default errors = `TRANSIENT_MODEL_ERRORS` ("a rate limit, an unavailable or overloaded model, a server error, or a connection error"); default `max_attempts` value: not stated on this page (example uses `RetryOnModelErrors(max_attempts=4)`). "it sends them with `ModelSettings['max_retries']` set to `0`".
- `UsageLimits.request_limit` default `50`, and it "bounds only `N`".

**Multiplication.** "one logical call can put up to `N`×`F`×`M`×`K` wire requests on the network." Worked example: "`3` × `1` × `3` × `2 = 18` requests". "The Anthropic and Groq SDKs retry *any* exception the HTTP client raises ... a 503 that a transport stopped by `stop_after_attempt(3)` gives up on goes on the wire 9 times".

**"Choosing one retry owner"** (options): `RetryOnModelErrors` "(recommended)"; the provider SDK ("This is what you get without configuring anything"); a retrying transport; a durable execution engine. `retry_after` waits are durable on Temporal, DBOS, AWS Lambda, Azure Durable Task, Absurd and pgtask; "Prefect can't", "Render Workflows can't".

**Tool retries.**
- Triggered "by a Pydantic `ValidationError` on the tool's arguments, by the tool (or its `args_validator`, or a tool hook) raising `ModelRetry`, by a tool timeout, and by the model calling a tool that doesn't exist."
- "The counter is keyed by tool name, and it resets on success. ... there is no run-wide tool-retry budget." "A tool name the model invented gets its own budget."
- "Exhausting a tool's budget raises `UnexpectedModelBehavior`."
- `ToolFailed`: `outcome='failed'`, "does **not** consume the retry budget, so repeated failures are bounded by `UsageLimits`".
- Audit: `RetryInfo` with `cause` (`'validation_error'`, `'model_retry'`, `'unknown_tool'`, `'unavailable_tool'`), `attempt`, `max_retries`; span attributes `pydantic_ai.tool.retry.cause/attempt/max_retries`; helper `is_retry`; `ERROR_OUTCOMES`.

**Output retries.** Text path: "one budget shared across the whole run"; tool path: per output tool. Both "raise `UnexpectedModelBehavior` when the budget runs out." Empty response with `output_type=str | None` "is a valid final result of `None`".

**What is never retried.**
- "`prepare` callbacks ... including `ModelRetry`, which is *not* turned into a retry there."
- "Exceptions other than `ModelRetry` and `ToolFailed`. Anything else a tool raises propagates out of the run rather than becoming a retry -- *unless* a capability implements `on_tool_execute_error`".
- "`ApprovalRequired` and `CallDeferred` ... they're control flow, not errors, and end the run with a `DeferredToolRequests` output instead of propagating".

**Idempotency of tools on retry.** **Not stated on this page** (the words "idempotent"/"side effect" do not appear). The page frames a tool retry as "a message to the model: the call didn't work, here is why, try again" (the model issues a new call), and the "Recovery scopes compared" table has a "Run restart" row: "Everything the run did, again, unless the new run resumes from the old one's message history" / "Your own code: nothing re-runs an agent for you, and each run starts with fresh retry budgets and usage limits". Idempotency guidance is on the DBOS, pgtask, Absurd and Temporal pages.

**4. Spec.** Not stated.

**5. State.** Retries stay in message history: "Because retries stay in the history, reusing that history in a later run replays the failures to the model. If you don't want the model to see its earlier mistakes, filter them out with a `ProcessHistory` capability."

**6. Interactions.** Durable: see owner table; on Temporal with `RetryOnModelErrors` "model errors become non-retryable in the activity automatically, so keep a bounded `maximum_attempts` for crashes and timeouts". Telemetry: "An HTTPX span per attempt, with HTTPX instrumentation on"; "a `model request attempt` span for each attempt that failed". Sub-agents: not stated.

**7. Limits.** "`UsageLimits` bounds only `N`". "`ModelSettings.timeout` applies per attempt -- a retrying SDK client re-arms it for every retry". Bedrock "retries through boto3 instead" of `httpx2`.

**8. Maturity.** "`RetryPromptPart` is deprecated ... will be removed in v3." Deprecated `TenacityTransport` / `AsyncTenacityTransport`.

---

## L. Timeouts (`core-concepts_timeouts.md`)

**1. What.** "Bounding how long one step inside a run may take, bounding the whole run, and ending a run from inside a tool are answered by separate mechanisms with separate failure modes. This page maps them."

**2. Where.** Core. No extra.

**3. Which timeouts exist (page's table), defaults, and what happens on expiry.**

| Bounds | How to set | Default | On expiry |
|---|---|---|---|
| One model request attempt (per chunk when streaming; SDK retries re-arm it) | `timeout` on `ModelSettings` | HTTP client Pydantic AI creates: "600-second total timeout (20 minutes for Google) with a 5-second connect timeout" | `ModelTimeoutError` (a `ModelAPIError`); "the run fails unless a `FallbackModel` or a transport retry handles it" |
| A whole model request (all SDK/transport attempts, backoff, reading the stream) | `request_timeout` on `ModelSettings` | not stated (unset) | `ModelRequestTimeout` (a `ModelAPIError`); "the run fails unless a `FallbackModel` falls back on it" |
| Wait for a streamed response to start | `first_event_timeout` on `ModelSettings` | not stated (unset) | `ModelRequestTimeout` with `setting='first_event_timeout'`; fallback moves on |
| A function tool call | `Agent(tool_timeout=...)`, or `timeout=` on a tool, or `FunctionToolset(timeout=...)` | not stated on this page | "The model receives a retried tool result `'Timed out after N seconds.'`, consuming that tool's retry budget. A `def` tool is not actually stopped: the deadline is enforced around the await, so the worker thread runs to completion" |
| A hook function | `timeout=` on the `@hooks.on.*` decorator | not stated | `HookTimeoutError`, "an `AgentRunError` and aborts the run" |
| Connecting to an MCP server | `MCPToolset(init_timeout=...)` | "default `5` seconds" | "The connection and `initialize` handshake fail" |
| A single MCP request | `MCPToolset(read_timeout=...)` | "default `300` seconds" | "The request fails; under the default `tool_error_behavior='retry'` the model sees it as a retryable tool error" |
| Opening a realtime session | `handshake_timeout` on `RealtimeModelSettings` | "default `30` seconds" | `RealtimeError` |
| Total work of a run | `UsageLimits` (requests, tool calls, tokens, cost) | (`request_limit` 50 per retries page) | `UsageLimitExceeded` |
| Wall-clock of a whole run | `timeout=` on `run()`, `run_sync()`, `run_stream()`, `run_stream_sync()`, `run_stream_events()`, `iter()` | none | `RunTimedOut`, "carrying everything the run completed" |

Example:

```python
from pydantic_ai import Agent, RunTimedOut

agent = Agent('openai:gpt-6.1-sol')


async def main():
    try:
        result = await agent.run('What is the capital of France?', timeout=30)
    except RunTimedOut as exc:
        history = exc.all_messages()  # (1)
        print(f'Timed out with {len(history)} messages to resume from')
        return
    print(result.output)
```

- "`all_messages()` includes the completed tool results and the partial response of an interrupted stream. Pass it as `message_history` to a new run to resume."
- "`RunTimedOut` subclasses `RunCancelled` ... It also subclasses `TimeoutError`".
- `RunContext.deadline` (UTC) and `RunContext.remaining_time()` are visible to tools.
- "In Temporal's terms, `timeout` is the start-to-close timeout of one attempt, and `request_timeout` is the schedule-to-close timeout of the request."

**Qualifications (quoted).**
- "**`ModelSettings['timeout']` is applied per model class, not universally.**" Other model classes ignore it with `UnsupportedSettingWarning`.
- "**`ModelSettings['request_timeout']` and `ModelSettings['first_event_timeout']` are enforced by Pydantic AI, on every model.**"
- "**Tool timeouts are enforced by `FunctionToolset` only, and each toolset carries its own.** `Agent(tool_timeout=...)` sets the default for tools you register *on the agent* -- it does not reach into a `FunctionToolset` you constructed yourself ... **Tools coming from an MCP server, an external toolset, or a custom `AbstractToolset` read neither; bound those with the server-side or transport-level timeout instead.**"
- A bare `TimeoutError` raised inside a tool with a configured timeout "is indistinguishable from the deadline expiring".

**4. Spec.** Not stated.

**5. State.** On `request_timeout` during streaming: "What has been streamed so far is kept in the message history as an `'interrupted'` response." Durable: "the deadline is stored as wall-clock time, so a run that's replayed or recovered keeps the deadline it started with."

**6. Interactions.**
- Sub-agents: "An agent run from a tool, as in agent delegation, inherits the deadline. Its own `timeout=` can make it earlier, but not later. When the shared deadline passes, the parent raises `RunTimedOut`; a sub-agent's own, shorter timeout fails just the delegate tool".
- Fallback: "Running out of time is cancellation, not a model error, so neither `ModelFallback` nor a `FallbackModel` falls back on it."
- Durable (`request_timeout`): "On Temporal, the deadline runs on the workflow's clock, as a durable timer. When it passes, the model request activity is cancelled, which also ends its activity retries, and `ModelRequestTimeout` is raised in the workflow." Elsewhere "the deadline runs on the process's clock, around the model request step, and a workflow that is recovered after a crash starts a fresh one."
- Durable (run `timeout=`): "The `TemporalDurability`, `DBOSDurability` and `PrefectDurability` capabilities take care of this; the deprecated wrapper agents reject `timeout=`." pgtask/Absurd: not stated.
- Deferred tools ("Ending a run from inside a tool" table): `ModelRetry` -> run continues, consumes retry budget; `ToolFailed` -> continues, no budget; "`ApprovalRequired` / `CallDeferred`: Ends the run with a `DeferredToolRequests` output, unless a `HandleDeferredToolCalls` handler resolves the call inline"; any other exception -> run ends unless a capability's `on_tool_execute_error` handles it. `RunContext.cancel()` ends with `RunCancelled`.
- UI adapters take `timeout=` too. Telemetry: not stated.

**7. Limits.** "The deadline is enforced with a timer on the asyncio event loop, so under another async backend, such as Trio, `timeout=` raises a `UserError` before the run starts." A sync (`def`) tool or hook "is not actually stopped". "Google and Mistral additionally reject an `httpx.Timeout` object".

**8. Maturity.** No labels.

---

## M. Going to Production (`production.md`)

**1. What.** A checklist page: "The rest of the page answers the questions teams ask before shipping an agent, each with the short answer and a link to the page that covers it in full." Includes one end-to-end example service (FastAPI + DBOS + approval + Logfire).

**2. Where.** "Pydantic AI, Pydantic Evals and Pydantic AI Harness are open-source, MIT-licensed Python packages that run in your own process, and durable execution runs on an engine you operate (or that engine's own cloud): there is no Pydantic-hosted agent runtime." Optional hosted services: Pydantic Logfire ("any OpenTelemetry backend works instead") and Pydantic AI Gateway ("calling providers directly works instead"). "commercial enterprise support from Pydantic".

**3. Every recommendation (headline + one line).**

Framing (before the questions):
- **Start from how a run begins and who is waiting.** Person in a web app: run inside a route, stream with a UI adapter, store each run's `Conversation` in your database. Nobody waiting: "A queue, an event or a schedule starts the run, as a job in your task queue". Person in a terminal: Pax / `Agent.to_cli()`.
- **Then decide what a crash costs.** "for most agents starting it again is fine. When starting a run over would repeat a lot of paid-for work and side effects, or the run is a workflow that itself waits days for an approval, put it on a durable execution engine ... `StepPersistence` (Harness) sits between the two: it lets you continue from the last tool-call snapshot without running an engine."

The eleven questions:
1. **What happens when the process crashes mid-run?** "The run is lost: you start it again, or continue from a `StepPersistence` snapshot (Harness); if a run must survive a crash partway through a step, put it on a durable execution engine". Also: "A step that was in flight when the process died runs again from its start, so make a tool with side effects safe to repeat, for example by passing an idempotency key to the API it calls."
2. **How does a human approve a risky action, and the run resume days later?** "Deferred tools end the run; a later run resumes it". "nothing stays in memory while you wait. Store the run's `Conversation`, which keeps the pending calls as `deferred_tool_requests`". "Store the returned conversation after every continuation". Warning "Approval guards against the model, not the client": "An approval submitted by a client is trusted as given. Authenticate the endpoint, and check authorization inside the tool for sensitive actions".
3. **How do I keep conversation state?** "Store the run's `Conversation` in your database", "serialized with `ConversationTypeAdapter` and keyed by its `conversation_id` (a `jsonb` column is enough)". "A conversation ID is a key, not a credential"; "serialize concurrent updates to one conversation, for example with a version column or a per-conversation lock".
4. **How do I bound cost and runaway loops?** "`UsageLimits` per run, `SpendLimits` per day, tenant or month". Keep `request_limit` alongside `cost_limit` ("Cost is best-effort"). `SpendLimits` (Harness) "is a brake, not a reservation ... budgets that span worker processes or restarts need a shared store instead of the default in-memory one". Also timeouts (`tool_timeout=30`), cancellation, `max_concurrency`, `ConcurrencyLimitedModel`, the `Caching` capability.
5. **What happens when a provider is down?** "A fallback model, transport retries, or Gateway failover": `ModelFallback`, `RetryOnModelErrors`; "choose one retry owner".
6. **Where do API keys go?** "Environment variables, or one Gateway key for every provider"; "load keys from your secret manager like any other credential".
7. **How do I see what happened?** "OpenTelemetry traces of every run, in Logfire or any OTel backend": `logfire.instrument_pydantic_ai()` or `Agent.instrument_all()` / `Instrumentation`. "Telemetry includes prompts, completions and tool arguments by default. To keep them out of Pydantic AI's spans, set `include_content=False` on `InstrumentationSettings`". Run metadata (tenant/user ID) "lands on the run span".
8. **How do I test and evaluate changes?** "Unit tests with `TestModel`, then evals on datasets and live traffic": `TestModel`/`FunctionModel`, `Agent.override`, `ALLOW_MODEL_REQUESTS = False`; Pydantic Evals; online evaluation ("That background work lives in your process, not on a job queue: sample and cap the concurrency of expensive evaluators"); "`ManagedPrompt` (Harness)"; "**an agent spec keeps the model, instructions and capabilities in a YAML or JSON file instead of code.**"
9. **How do I limit what the agent can touch?** "Per-caller tools, approval, and a sandbox for model-written code": "give the agent only the tools the current caller may use, by building the toolset per run or filtering it against the user in your dependencies"; "treat a history sent by a client as untrusted input"; sandboxes (BoxLite, Smol, E2B, Modal); Harness guardrails and prompt injection defender.
10. **How do I serve it to a frontend?** "AG-UI or Vercel AI streams from any ASGI app". "The adapter endpoint is not an authentication boundary". "For a durable run or a background job, the endpoint starts the run elsewhere and streams its events back." "the built-in web chat UI is for local development, not production."
11. **How do I deploy it?** "As your own Python process: a web app, a worker, a pipeline step or a function". Web service: "A conversation's state lives in what you store or in the durable engine, not in the process, so any instance can continue any conversation." Worker (Celery, Dramatiq, arq): "A retry starts the run over, repeating its model requests and any tool side effects, so make tools with side effects safe to repeat; a durable engine's workers ... resume from the last completed step instead." Also pipeline step, serverless (AWS Lambda durable functions), voice agent, GitHub Agentic Workflows. `max_concurrency`, `UseThreadExecutor`, background tools (Harness).

**"What you get compared to a checkpointer"** (Pydantic AI "splits those jobs"):
- "**Crash recovery inside a run** is durable execution, at the granularity of one model request or journaled tool call."
- "**Pausing for a human** needs no live process: deferred tools end the run and a later run picks it up."
- "**Continuing between runs** is the stored `Conversation`. `StepPersistence` (Harness) adds message-history snapshots at each settled tool-call boundary, to continue or fork a run from, and a tool-effect ledger that records whether each tool call started, returned or raised: a call that never finished has an unknown outcome, so check the external system before running it again. Snapshots hold messages only, not the usage and pending deferred calls a `Conversation` carries".

**Engine choice sentence.** "The service above uses DBOS because it runs in your process against Postgres or SQLite, with no server to operate; Temporal and Restate run a server that your workers connect to, Prefect and Airflow fit when you already orchestrate with them, and Absurd and pgtask (Harness) run on Postgres alone." "an agent takes one engine at a time."

**Key code (approval without an engine).**

```python
from pydantic_ai import Agent, ConversationTypeAdapter, DeferredToolRequests

agent = Agent('anthropic:claude-sonnet-5-5', output_type=[str, DeferredToolRequests])


@agent.tool_plain(requires_approval=True)
def issue_refund(order_id: str, amount: float) -> str:
    return f'Refunded {amount} on order {order_id}'


async def start(prompt: str) -> bytes:
    result = await agent.run(prompt)
    if isinstance(result.output, DeferredToolRequests):
        ...  # ask a person about each call in result.output.approvals
    return ConversationTypeAdapter.dump_json(result.conversation)  # store under result.conversation_id


async def resume(stored: bytes, approvals: dict[str, bool]) -> tuple[bytes, str | DeferredToolRequests]:
    conversation = ConversationTypeAdapter.validate_json(stored)
    assert conversation.deferred_tool_requests is not None
    result = await agent.run(
        conversation=conversation,
        deferred_tool_results=conversation.deferred_tool_requests.build_results(approvals=approvals),
    )
    return ConversationTypeAdapter.dump_json(result.conversation), result.output  # store it again
```

End-to-end service (DBOS): `@DBOS.workflow() async def support_run`, loop `while isinstance(output := result.output, DeferredToolRequests)`, `await DBOS.recv_async('approvals', timeout_seconds=7 * 24 * 3600)`, `DBOS.set_event_async('state', ...)`, endpoints `POST /runs`, `GET /runs/{run_id}`, `POST /runs/{run_id}/approvals` (`DBOS.send_async`). Tool is `@agent.tool_plain(requires_approval=True)` + `@DBOS.step()  # DBOSDurability doesn't wrap function tools, so mark side effects as steps`. "To stay short, it leaves out what you add before exposing it: authentication and checks that the caller owns the run, deduplication of repeated requests, and usage limits."

**4. Spec.** Yes, mentioned: "an agent spec keeps the model, instructions and capabilities in a YAML or JSON file instead of code."

**5. State.** `Conversation` = "the messages, the running usage that `UsageLimits` keep counting across turns and approvals, the `conversation_id` that correlates its runs, and any pending deferred calls."

**6. Interactions.** Approvals: "under a durable engine the workflow can wait for the decision itself ...; and when the approver is in the same process, a `HandleDeferredToolCalls` handler resolves calls inline without ending the run." "an approval can come back with edited arguments or a denial message the model sees." Unattended: `ToolCallJudge`, `ApprovalReviewer` (Harness).

**7. Limits.** `UsageLimits`: "`request_limit` counts turns of the agent loop, not every attempt sent to a provider, and tokens and cost are checked after a response arrives, so the request that crosses a limit has already been paid for". `SpendLimits`: "spend can overshoot". `ConcurrencyLimitedModel` caps "concurrency, not requests per minute". Bubblewrapped Workspace "is not a security boundary".

**8. Maturity.** MIT; enterprise support offered; "Built with Pydantic AI" case studies referenced. No version labels.

---

## N. Pydantic AI vs LangChain & LangGraph (`comparisons_vs-langchain-langgraph.md`)

**Vendor's own comparison** (published on pydantic.dev; "*Last checked: 2026-09-24*"; sources listed: "LangGraph overview" and "LangGraph durable execution" on docs.langchain.com). The LangChain column is mostly one-word cells; no benchmarks or evidence are given.

**Framing.** "LangChain is a large Python ecosystem: LangGraph underneath it for graph-based control flow, `deepagents` for its coding harness, and a large catalogue of integrations. Pydantic AI does it from one typed `Agent` with plain Python control flow: `pydantic-graph` when you want an explicit graph, a Harness SDK of ready-made capabilities and complete agents, and validation from the library you already use." A `migrating-langchain-to-pydantic-ai` skill "ports an existing application to Pydantic AI one working path at a time".

**Framework table (claim about LangChain & LangGraph | claim about Pydantic AI and Harness SDK).**

| Row | LangChain & LangGraph | Pydantic AI and Harness SDK |
|---|---|---|
| Language | Python | Python |
| License | MIT | MIT |
| Model providers | Many | Many |
| Extensibility | "Middleware, callbacks" | "Capabilities and toolsets; 100+ with the Harness SDK" |
| Harnesses | "`deepagents`, or your own on LangGraph" | "Built-in `Coder` and `Researcher`, or compose your own, and run any of them in Pax" |
| Observability | "OpenTelemetry via LangSmith" | "OpenTelemetry, including Pydantic Logfire" |
| Enterprise support | "With LangSmith Enterprise" | "For the framework itself, no platform required" |
| Durable execution | "Yes" | "Nine integrations" |
| Interfaces | "LangSmith Agent Server, Fleet" | "Pax coding terminal (`pax --agent` runs yours), legacy CLI (`clai`), web chat, AG-UI, Vercel AI, ACP (experimental), GitHub Agentic Workflows" |
| Realtime voice | "No" | "Realtime" |
| Evals | "Yes" | "Pydantic Evals" |
| Image generation | "Provider-hosted tools only" | "Image Generation" |

**Features table.**

| Row | LangChain & LangGraph | Pydantic AI and Harness SDK |
|---|---|---|
| Multi-agent | Yes | "Subagents, delegation, or `pydantic-graph`" |
| Planning | Yes | Planning |
| Skills | Yes | Skills |
| Memory | Yes | Memory |
| Compaction | Yes | Compaction |
| Guardrails | Yes | Guardrails |
| Code sandboxes | Yes | "Your machine, SSH and 11 sandboxes, with per-path authority" |
| Browser use | "Provider-hosted tools only" | "Web & research, and computer use on a desktop in 11 sandboxes" |

**FAQ claims (Pydantic AI only).**
- "Do you have a graph library? Yes. `pydantic-graph`: typed nodes, edges from return types, and persistence for pausing and resuming. Reach for it when the control flow is a real state machine; plain Python and sub-agents cover the rest."
- "Can I control which content my agent treats as instructions? Yes. What a capability tells the model mid-conversation is a typed part that records who wrote it (you, your user, or nobody you trust) ... Tool results and fetched pages stay data on every provider, and text that imitates the framework's own frames is flagged to the model."

**Not stated on this page:** anything about LangGraph checkpointers, interrupts/human-in-the-loop, Postgres savers, LangGraph Platform pricing, performance, or MCP support in either framework. (The production page, not this one, contrasts with "frameworks built around a checkpointer".)

Fields 2-8: not applicable (comparison page). Maturity signal: "ACP (experimental)".

---

## O. Pydantic Evals (`evals_evals.md`)

**What pydantic-evals provides (one paragraph).** "**Pydantic Evals** is a powerful evaluation framework for systematically testing and evaluating AI systems, from simple LLM calls to complex multi-agent applications. It grades an agent's final outputs and its trajectory (the sequence and arguments of its tool calls), against datasets in code or, with online evaluation, against a sample of live production traffic." Data model: a `Dataset` holds many `Case`s (`name`, `inputs`, `expected_output`, `metadata`, case-specific evaluators); an Experiment runs one Task (any function) over the cases with `Evaluator`s and returns an `EvaluationReport` (`report.print(...)`). Evaluator kinds listed: built-in (exact match, `IsInstance`, ...), LLM as a Judge, custom (`Evaluator.evaluate(ctx: EvaluatorContext) -> float`), span-based (OpenTelemetry traces, "Evaluate internal agent behavior (tool calls, execution flow)"), agentic/trajectory evaluators, online evaluation. How-to guides listed: Logfire integration, dataset management ("Save, load, generate"), concurrency, retry strategies, metrics & attributes, case lifecycle hooks. Batch pricing: "To evaluate an agent at batch prices, add `BatchModelRequests` to it".

**2. Where.** Separate package `pydantic-evals` (`pip install pydantic-evals`). "`pydantic-evals` does not depend on `pydantic-ai`, but has an optional dependency on `logfire`" - extra `pydantic-evals[logfire]`. (The production page says `pydantic-ai` "includes `pydantic-evals`".)

**3. Key API.**

```python
from pydantic_evals import Case, Dataset
from pydantic_evals.evaluators import Evaluator, EvaluatorContext, IsInstance

case1 = Case(
    name='simple_case',
    inputs='What is the capital of France?',
    expected_output='Paris',
    metadata={'difficulty': 'easy'},
)

dataset = Dataset(
    name='capital_quiz',
    cases=[case1],
    evaluators=[IsInstance(type_name='str'), MyEvaluator()],
)


async def guess_city(question: str) -> str:
    return 'Paris'


report = dataset.evaluate_sync(guess_city)
report.print(include_input=True, include_output=True, include_durations=False)
```

Also `dataset.add_evaluator(...)`.

**Can datasets be YAML?** Yes: "**Dataset creation**: Define cases and evaluators in YAML/JSON, or directly in Python"; "you define all evaluation components ... in Python code, or as serialized data loaded by Python code." File format details are on the Dataset Management page (not in this set).

**Is Logfire required?** No. "You write and run evals in code, and can write the results to disk or view them in your terminal or in Pydantic Logfire." Logfire is "an optional dependency ... if you'd like to use OpenTelemetry traces in your evals, or send evaluation results to logfire." "Logfire serves as an observability layer".

**4. Spec.** Datasets: YAML/JSON (above). Agent specs: not applicable.

**5. State.** Report object "that you can serialize and store"; nothing persisted by default.

**6. Interactions.** Span-based evaluation uses OpenTelemetry traces ("Also ensures eval assertions align with production telemetry"). Durable execution, deferred tools, sub-agents: not stated.

**7. Limits / caveats.** "Evals are an Emerging Practice ... Anyone who claims to know exactly how your evals should be defined can safely be ignored." "classical code-based tests are cheaper and easier than tests which require either human or machine review of model outputs."

**8. Maturity.** No version or beta labels on this page.
