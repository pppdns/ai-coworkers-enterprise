# Pydantic AI docs fact sheets: multi-agent, memory, skills, persistence

Source: local copies in `scratchpad/pdocs/` (downloaded 2026-11-28 from pydantic.dev). Quotes are verbatim. "not stated" = the page does not say. Every Harness page carries the same banner: "While Pydantic AI Harness is on 0.x releases, the API may change between minor releases; when it does, deprecation warnings and release-note migration guidance tell you (or your agent) exactly how to upgrade."

Pages: [SubAgents](#1-harness_subagentsmd) | [Multi-agent guide](#2-guides_multi-agent-applicationsmd) | [Peers](#3-harness_peersmd) | [Advisor](#4-harness_advisormd) | [Memory](#5-harness_memorymd) | [Skills](#6-harness_skillsmd) | [Conversation stores](#7-harness_conversation-storemd) | [Conversation search](#8-harness_conversation-searchmd) | [Step persistence](#9-harness_step-persistencemd)

---

## 1. harness_subagents.md

**1. What it is.** "Let an agent delegate self-contained tasks to named child agents, each in its own run with its own message history." `SubAgents` "takes a sequence of `SubAgent` entries and exposes one `delegate_task(agent_name, task)` tool. Each delegation runs the chosen sub-agent in its own run, which never sees the parent conversation, and returns its output to the parent." The roster is listed in the system prompt by name and `description`.

**2. Where it lives.** `pydantic_ai_harness` (`from pydantic_ai_harness import SubAgent, SubAgents`; more in `pydantic_ai_harness.sub_agents`; old path `pydantic_ai_harness.subagents` is deprecated). Pip extra: not stated. External services: none required. Optional: Temporal / DBOS (durable execution); a user-written `SubAgentTransport` for remote workers.

**3. Key API.**
- `SubAgents(agents=(), models={}, agent_folders=None, agent_overrides={}, tool_resolver=None, forward_usage=True, inherit_tools=False, shared_capabilities=(), event_stream_handler=None, tool_name='delegate_task', id='sub_agents', tool_retries=2, contain_errors=False, workspace=None, workspace_resolver=None, forward_deferred_calls=False, deferred_state_store=None, include_self=False, max_depth=3, task_control=None, dynamic_agents=None)`
- `SubAgent(agent, name=None, description=None, models=None, usage_limits=None, timeout_seconds=None, max_calls=None, on_failure=None, contain_errors=None, on_model_error=None, read_only=False, resumable=True, can_ask_questions=True, keep_partial_output=False)`
- `TaskControl(remote_agents=(), transport=None, accept_timeout=30.0, auto_background_after=None, max_running_tasks=None, forward_events=False)`
- Others: `ModelOption(model, description=..., settings=...)`, `AgentOverride(model=, effort=)`, `DynamicAgents(models=(), max_agents=5, factory=None)`, `RemoteSubAgent(name=, description=, resumable=True, can_ask_questions=True)`, `SubAgentWorker(agents={...}, transport=, deps=, retries=0, max_conversations=1000)`, `SubAgentTransport` (ABC: `send`, `receive`, optional `release`), `InMemoryTransport`, `serialize_message` / `deserialize_message`, `DelegationTasks(directory=...)`, `DelegationReports(tasks, conversation_id=..., priority=...)`, `delegated_requests()`, `delegated_results()`, `DeferredStateStore`, `InMemoryDeferredStateStore`, `DelegationWorkspaceRequest`.
- Tools given to the model: `delegate_task(agent_name, task)` (+ `model` with a `models` menu, + `working_directory` with `workspace_resolver`). With `task_control`: `delegate_task(agent_name, task, background=False, resume=None)`, `list_tasks()`, `check_task(task_id)`, `message_task(task_id, message)`, `answer_task(task_id, answer)`, `cancel_task(task_id, force=False)`; the child gets `ask_parent(question)`. With `dynamic_agents`: `create_agent(name, description, instructions, model=None)`.

```python
from pydantic_ai import Agent
from pydantic_ai_harness import SubAgent, SubAgents

researcher = Agent('anthropic:claude-opus-5-5', name='researcher', description='Researches a topic')
writer = Agent('anthropic:claude-opus-5-5', name='writer', description='Turns notes into polished prose')

orchestrator = Agent(
    'anthropic:claude-opus-5-5',
    capabilities=[SubAgents(agents=[SubAgent(researcher), SubAgent(writer)])],
)

result = orchestrator.run_sync('Research the history of TLS and write a one-paragraph summary.')
print(result.output)
```

**4. What it requires.**
- Workspace / file system: not for explicit `agents`. `agent_folders` reads definitions "at the start of every run from the run's workspace" (folder-name `str`: "A run without a workspace skips them"; path sequence: "A run without a workspace fails at its start"), or from `workspace=LocalWorkspaceBackend('/app')`. Shell / sandbox: not required.
- Database: none built in. `deferred_state_store`: "Unset, each `SubAgents` keeps the states in memory (`InMemoryDeferredStateStore`, at most 1000 for at most a day by default), so resume through the same instance, in the same process; pass a `DeferredStateStore` of your own, such as one backed by your database, to resume in another." No bundled DB-backed `DeferredStateStore` is named; its interface is not shown on the page.
- `DelegationTasks(directory=Path('.task-history'))` saves task metadata and histories as files: "Metadata and final or interrupted histories are saved atomically under `directory`." "don't share `directory` between hosts."
- Tenant / scope / namespace column or argument: not stated.

**5. YAML/JSON spec.** Python only: "`SubAgents` is not serializable through the agent spec, since it holds live `Agent` instances, so `get_serialization_name()` returns `None`." Separate from the agent spec, delegates can be declared as files: "every Claude-style `*.md` and Codex-style `*.toml` file in those folders is loaded as a sub-agent" (see below).

**6. Per-run configurability.**
- Disk roster is re-read per run (`for_run`: "A per-run copy when agent folders are read; otherwise `self`"; `before_run`: "Read the agent folders' definitions through the workspace and rebuild this run's roster").
- `workspace_resolver` is an async callback receiving "the parent `RunContext` and a `DelegationWorkspaceRequest`".
- `tool_resolver` signature is `Callable[[str], Sequence[AgentToolset[object]] | None]` (tool name only, no run context).
- A roster (`agents=`) that is a function of deps / run context: not stated. Run-level capabilities exist ("Disk definitions are not part of the merge: the per-run copy reads them in `before_run`, after run-level capabilities are combined"), and "Passing `SubAgents(include_self=True)` itself to `run()` raises a `UserError`".
- Under a bound `DelegationTasks`: "`agents`, `aliases`, and `instructions` extend the roster and guidance only inside the bound scope; they do not add delegation to an agent without `SubAgents`."
- Deps: "Each sub-agent gets the parent run's `deps`".

**7. State.**
- Each child has its own message history and its own `conversation_id` ("A child run has its own `conversation_id`"; spans also carry `pydantic_ai.root_conversation_id`).
- Process memory: `max_calls` counts ("Counts are per `Agent.run` (a `run_id`) and cleared when it ends"); default deferred-state store; the per-run `DelegationTasks` owner (asyncio tasks).
- Files: `DelegationTasks(directory=...)`; optional `step_store` "to checkpoint through `StepPersistence` and recover a process-killed child's latest frontier".
- Remote: "The worker keeps up to `max_conversations` task conversations (default `1000`) for resuming. A conversation stays in its worker".

**8. Interactions.**
- Deferred tools / approvals (default): "A sub-agent run that ends with `DeferredToolRequests` ... is soft too by default. The parent's model cannot approve the child's tool calls or resume its run ... so the delegation returns a steering message naming the sub-agent and why it stopped, or the `on_failure` message."
- With `forward_deferred_calls=True`: "The delegate call raises `ApprovalRequired` instead, so the parent run ends with `DeferredToolRequests` too, and its caller answers the sub-agent's calls the way it answers the parent's own. The parent's `output_type` must include `DeferredToolRequests`, or a `HandleDeferredToolCalls` handler on the parent must answer them through the same two functions". "`delegated_requests()` lists the sub-agent's calls in place of the delegate call that stopped on them, each under the delegate call's ID and its own joined by `:` (`'c1:e1'`), with an `agent_path` metadata entry naming the delegates it was made under, outermost first. `delegated_results()` routes the answers back." "The next run resumes the sub-agent from its own history with those answers, so the calls it already ran don't run again". "A delegate that sets `forward_deferred_calls` too passes its own delegates' calls up the same way."
- "Only the sub-agent decides which of its calls need approval. Approving the delegate call itself ... approves none of them".
- "The sub-agent's history waits on the server, in `deferred_state_store`, until the answers arrive. A resume takes it out of the store before the sub-agent runs, so the answers resume it at most once ... if the resumed delegation fails, a retry raises `UserError` rather than run approved calls again."
- "Durable execution and `task_control` don't support it: `forward_deferred_calls=True` with either raises an error."
- UI adapters: "Whatever approves the `delegate_task` call itself, such as a handler that doesn't use them or a UI adapter like AG-UI, which shows the user only that call, approves none of the sub-agent's calls."
- Durable execution: "By default, on Temporal a delegation to an agent other than `self` runs in an activity, and on DBOS it runs inline in the parent workflow, so a delegate's own durability does nothing." Child-workflow opt-in via `SetToolMetadata(tools=['delegate_task'], temporal={'child_workflow': {}})`; then "`include_self`, `inherit_tools`, `models`, `shared_capabilities`, `event_stream_handler`, `dynamic_agents`, `task_control`, and a delegate's `max_calls` rely on parent-run state the child workflow doesn't receive, so a delegation with any of them raises a `UserError`", "The delegate's usage isn't reliably counted in the parent run's usage, and the parent's usage limits don't bound it", and `max_depth` "no longer bounds the tree". "On Temporal, `agent_folders` is not supported." "Under any durability capability, `SubAgents` needs an `id`".
- Telemetry: "Plain delegation adds no OpenTelemetry spans: the child run's own spans nest under the parent's tool-call span." Typed capability events in the `sub_agents` namespace: `DelegationStartedEvent`, `DelegationFinishedEvent` (`agent_name`, `outcome`, `output`, `truncated`, `usage`, `duration_ms`); `task` and `output` cut at `MAX_EVENT_TEXT_CHARS` (4096). Task control adds zero-duration spans (`sub_agents vetoed`, `sub_agents task backgrounded`, ...). Remote: `trace_context` ("W3C trace context of the delegation, so a worker in another process continues the delegating run's trace").
- Guardrails/hooks on the parent do not see child tool calls unless shared: with `include_self`, "a guardrail, approval gate, or audit hook bound next to `SubAgents` sees the delegate's tool calls, not only the `delegate_task` call". For other delegates use `shared_capabilities`.

**9. Limits, caveats, security warnings (verbatim).**
- "`task` must be self-contained, since the sub-agent does not see the parent conversation." "The parent gets `str(result.output)`."
- "The parent's tools are not passed on. A sub-agent runs with its own tools."
- "`inherit_tools=True` is deprecated and emits a `HarnessDeprecationWarning`."
- "Delegation depth is capped. ... `max_depth` (default `3`, counting the top-level run)". But: "Each `SubAgents` stops offering delegation at its own `max_depth`, so a delegate with a higher limit can go deeper than its parent's."
- "Delegates inherit everything, including what may not suit a sub-task. An `AskUser` capability bound to the agent can prompt the user from inside a delegation." (about `include_self`)
- "An _unexpected crash_ ... propagates by default and aborts the parent run."
- `keep_partial_output`: "The text has not passed the child's output validation ... so leave this off for a child whose guardrails keep content from its parent."
- Read-only delegates: "Limit the delegate to trusted read-only tools too, since arbitrary Python tools can bypass the workspace API."
- Workspace authority: "so no file gets more authority in the child than the parent gives it."
- Remote: "The transport is the trust boundary. Anyone who can send to it can run the served agents, with their tools and `deps`, and read what they return. Put authentication, authorization, and network binding in your transport." "The protocol has no heartbeats." "serve each remote agent name from one worker: a follow-up that reaches another worker fails."
- Disk definitions: "A definition file below `'operator'` authority ... is not loaded". "Nothing in a definition file is executed." "full YAML frontmatter is not supported." "`model` and `color` are ignored".
- Task reports: "the task-control instructions tell the model both are untrusted task data."
- "Task control and `DelegationTasks` run tasks as asyncio tasks, so AnyIO's Trio backend is not supported."
- "As with any capability event, a listener that raises aborts the parent run."
- "Only one `SubAgents` on an agent can set `task_control`." Two `SubAgents` share `id='sub_agents'` and merge rosters ("Only `agents`, `models`, and `include_self` are composed"; everything else "must agree").
- Sub-agent permissions narrower than the caller's (tool/permission subsetting): not stated, apart from deps forwarding, workspace authority and `read_only`.

**10. Maturity signals.** 0.x banner. Several deprecations on one page (`inherit_tools`, `duration_seconds`, renamed event classes, `pydantic_ai_harness.subagents` import path, `MINIMUM_EFFORT_FLOOR`/`clamp_effort`). "Task control, remote agents, and created agents are a port of `subagents-pydantic-ai`, a community package by Vstorm (MIT licensed)." Open issue referenced: #14194. Mentions of "Pax" (a host application) and `Coder` as users of these features. "The deprecated wrapper agents, such as `TemporalAgent`, give a run no durability capability, so the checks below can't catch them".

### Explicit answers: SubAgents

- **How a sub-agent is defined.** A Python `Agent` object wrapped in `SubAgent(agent, ...)`. "A delegate's name ... is the agent's own `name` or a `SubAgent(name=...)` override. An agent with neither is rejected, and two delegates with the same name are an error." Alternatives: (a) disk files via `agent_folders` (Claude-style `*.md` with frontmatter `name`, `description`, `tools`/`allowed-tools`; Codex-style `*.toml` with `name`, `description`, `developer_instructions`, `tools`); (b) `include_self=True` lists the running agent as `self`; (c) `RemoteSubAgent(name=..., description=...)` served by a `SubAgentWorker`; (d) `dynamic_agents` (`create_agent` tool). Not definable through the YAML/JSON agent spec.
- **What the delegate inherits.**
  - Deps: yes. "Deps are forwarded. Each sub-agent gets the parent run's `deps`, so it shares the parent's `AgentDepsT`". (Remote: "its own model, tools, and `deps`, which never cross the transport".)
  - Tools: no. "The parent's tools are not passed on. A sub-agent runs with its own tools." Disk agents: "Without a `tool_resolver`, a disk agent gets no tools and its `tools` frontmatter is ignored."
  - Capabilities: only `shared_capabilities`, or everything with `include_self=True` ("every capability, toolset, and instruction bound to it registers again in the child run"; "Capabilities, toolsets, instructions, and model settings passed to the parent's `run()` do not reach the delegate").
  - Model: explicit delegates use their own; resolution order "The key the parent passed, else the delegate's first allowed key, else the delegate's own model, else the parent run's model." "Disk agents inherit the parent run's model by default."
  - Usage / limits: "Usage is shared by default. Each sub-agent run gets the parent's `usage`, so token usage aggregates and a parent `usage_limits` applies across the whole agent tree. Set `forward_usage=False` to give each sub-agent run its own accounting." Per-delegate `usage_limits` gives isolated accounting, added to the parent's afterwards.
  - History: no. "its own run, which never sees the parent conversation".
  - Workspace: "The workspace is inherited, unless `workspace_resolver` selects another directory. Parent read-only restrictions still apply."
  - `event_stream_handler`: forwarded if set.
- **`shared_capabilities`.** "Capabilities applied to every sub-agent run, in addition to whatever each sub-agent already has." "for example a common guardrail, memory, or planning capability, without rebuilding each `Agent`." Type `Sequence[AgentCapability[AgentDepsT]]`. Not available with child workflows (raises `UserError`).
- **Approvals raised inside a delegate.** Default: soft outcome, steering message, child cannot be resumed by the parent model. With `forward_deferred_calls=True`: delegate call raises `ApprovalRequired`, the parent run ends with `DeferredToolRequests`, the caller reads them via `delegated_requests()` (IDs like `'c1:e1'`, `agent_path` metadata) and answers via `delegated_results()` on the next `run(message_history=..., deferred_tool_results=...)`; the child's history waits in `deferred_state_store` (in-memory by default: same instance, same process; supply your own `DeferredStateStore` to resume in another process). Not supported with durable execution or `task_control`.
- **Background / parallel.** Parallel: "Delegations the model issues in parallel run as independent sub-agent runs." Background: only with `task_control=TaskControl()` or a bound `DelegationTasks` owner ("`SubAgents` delegates in the foreground only, unless a caller opens and binds a `DelegationTasks` owner"). Reports arrive as `<task_output>` data on the user channel; "A top-level run whose model ends while background tasks still run waits for them".
- **Handoff vs agent-as-tool.** The page describes only delegation (child returns `str(result.output)` to the parent). The word "handoff" does not appear; a transfer of the conversation to another agent is not stated on this page. (The multi-agent guide points to output functions for that.)
- **Why the page is long (3,400 lines): main sections.** The problem; The solution; The tool; Deps, usage, tools, and capabilities; Delegating to the agent itself; Per-delegate run controls; Per-delegation model selection; Per-delegation working directory; Failure handling (+ Approving a delegate's tool calls); Events; Task control (+ Task events, Remote sub-agents, Agents the model creates); Managed delegation sessions (Opening/depth/restoring, Controlling tasks, Observing and saving tasks, Usage and scope); Durable execution (Delegates as child workflows); Loading sub-agents from disk (Definition format, Models and effort, Tools, Precedence); Configuration; Notes; then an API reference from line ~930 to 3,400, most of it one block per event class (about 25 event types with repeated attribute lists).

---

## 2. guides_multi-agent-applications.md

**1. What it is.** A core guide naming "roughly five levels of complexity" for multi-agent apps, with hand-written examples for delegation and programmatic hand-off, and pointers to Harness capabilities for the rest.

**2. Where it lives.** Core `pydantic_ai` docs (guide). References Harness (`SubAgents`, `Planning`, `FileSystem`, `Shell`, `CodeMode`, `Coder`) and `pydantic_graph`. Pip extra: not stated. External services: none; Logfire / any OTel backend for tracing.

**3. Key API.** `Agent(..., name=...)`, `@agent.tool`, `RunContext`, `agent.run(prompt, deps=ctx.deps, usage=ctx.usage)`, `UsageLimits(request_limit=, total_tokens_limit=, cost_limit=, tool_calls_limit=)`, `RunUsage`, `message_history=`, `result.all_messages()`, `CancellationToken`, output functions.

```python
@joke_selection_agent.tool
async def joke_factory(ctx: RunContext, count: int) -> list[str]:
    r = await joke_generation_agent.run(  # (4)
        f'Please generate {count} jokes.',
        usage=ctx.usage,  # (5)
    )
    return r.output  # (6)
```

**4. Requires.** Nothing beyond core for delegation and hand-off. Workspace/shell/sandbox only for the "Deep Agents" pieces. Database: not stated.

**5. Spec.** Not stated (all examples are Python).

**6. Per-run configurability.** Hand-written delegation passes whatever it wants per call (`deps=ctx.deps`, `usage=ctx.usage`). "Generally the delegate agent needs to either have the same dependencies as the calling agent, or dependencies which are a subset of the calling agent's dependencies."

**7. State.** "agents are stateless and designed to be global". Conversation state is passed explicitly with `message_history`.

**8. Interactions.**
- Cancellation: "Cancellation is run-scoped: a delegate agent cancelling itself surfaces to the parent as a failed tool return rather than cancelling the parent, and a shared `CancellationToken` cancels a whole tree of runs at once."
- Temporal: "A tool running in a Temporal activity receives a copy of the run context, so `usage=ctx.usage` does not carry the delegate's usage back to the parent run."
- Telemetry: `name` "labels each agent's run span"; `logfire.instrument_pydantic_ai()`; "Pydantic AI's instrumentation is built on OpenTelemetry, so you can also use any OTel-compatible backend."
- Approvals: only a pointer, "Human-in-the-loop -- approval workflows for dangerous operations ... See Requiring Tool Approval."

**9. Caveats (verbatim).**
- "`run_sync()` and `run_stream_sync()` cannot be used inside a tool, output function, or other function called during an agent run, and raise `UserError` there."
- "monetary cost cannot be reconstructed from its aggregate token counts because models may have different pricing."
- Initializing deps inside a tool call "should often be avoided since it can be significantly slower than reusing connections etc. from the parent agent."

**10. Maturity.** Core guide; no 0.x banner on this page itself. Example model IDs on the page: `'openai:gpt-6.1-sol'`, `'google:gemini-4-hydrogen'`.

### Explicit answer: patterns named and what each is built with

| # | Pattern | Built with |
|---|---|---|
| 1 | "Single agent workflows" | plain `Agent` ("what most of the `pydantic_ai` documentation covers") |
| 2 | "Agent delegation" | "agents using another agent via tools, either wired up by hand or with the Harness's `SubAgents` capability". By hand: an `async def` tool that awaits `delegate.run(..., deps=ctx.deps, usage=ctx.usage)`. "Write the delegation tool by hand ... when you need control `SubAgents` doesn't give you -- a bespoke tool schema, per-delegate argument validation, or passing the parent's message history through." |
| - | Full hand-off without returning (mentioned under delegation) | "If you want to hand off control to another agent completely, without coming back to the first agent, you can use an output function." |
| 3 | "Programmatic agent hand-off" | "one agent runs, then application code calls another agent"; "application code and/or a human in the loop responsible for deciding which agent to call next"; "Here agents don't need to use the same deps."; pass `message_history` to give the next agent the conversation. |
| 4 | "Graph based control flow" | "a graph-based state machine" (Pydantic Graphs; page only links out) |
| 5 | "Deep Agents" | Harness capabilities: `Planning`; `FileSystem` and `Shell`; `SubAgents`; `Shell` with `DockerContainer`, and `CodeMode`; Compaction; "Requiring Tool Approval"; Durable Execution. "`Coder` combines file system, shell, delegation, and context management capabilities into a coding agent". |

---

## 3. harness_peers.md

**1. What it is.** "Let an agent discover and message other agent sessions without controlling their runs. Use Peers when separately owned sessions need to exchange context, rather than delegate work to a child agent." The model gets `list_peers` and `send_message`; incoming messages are injected before/after model requests.

**2. Where it lives.** `pydantic_ai_harness` (`from pydantic_ai_harness import Peers`; `pydantic_ai_harness.peers`). Pip extra: not stated. External services: none bundled; cross-process transport is the host's job.

**3. Key API.** `Peers(network, handle=None, inbox=None)` where `network` is `PeerConnection | InMemoryPeerNetwork`; defaults `max_messages_per_run=10`, `max_listed=30`. `InMemoryPeerNetwork().join(*, handle, inbox=None, workspace='', title='') -> PeerConnection`. `LocalPeerInbox(path=..., accepting=...)`. Protocols: `PeerConnection` (`peers()`, `send(recipient, text, *, key, reply_to=None)`), `PeerInbox` (`take(run_id)`, `acknowledge(message_id)`, `release(run_id)`). Data: `PeerInfo`, `PeerMessage`, `PeerSender`, `PeerDelivery` (status `delivered` / `queued` / `refused`), `PeerMessagePart`, `read_peer_message(part)`. Constants `MAX_MESSAGE_BYTES` (16384), `MAX_PENDING` (50). Model tools: `list_peers(query='')`, `send_message(to, text, reply_to=None)`.

```python
from pydantic_ai import Agent
from pydantic_ai_harness import Peers
from pydantic_ai_harness.peers import InMemoryPeerNetwork

network = InMemoryPeerNetwork()
alice = Agent('anthropic:claude-opus-5-5', name='alice', capabilities=[Peers(network)])
bob = Agent('anthropic:claude-opus-5-5', name='bob', capabilities=[Peers(network)])

alice.run_sync('Use list_peers to find bob, then send_message with your findings about the migration.')
result = bob.run_sync('Review the migration findings sent by alice.')
print(result.output)
```

**4. Requires.** No workspace, shell or sandbox. No database. Optional file: "`LocalPeerInbox(path=...)` saves pending messages to an atomically replaced JSON file at a host-chosen per-recipient path. Use a private directory for that path." Tenant/scope argument: not stated ("The host owns peer identity, routing, authentication").

**5. Spec.** Python only: `get_serialization_name` "Not spec-serializable: the capability holds a live network and inbox."

**6. Per-run configurability.** `for_run`: "Start each run with its own send count, duplicate set and taken messages." "Binding `Peers(network)` to the same agent again, as a run capability or from a capability function, keeps its handle and inbox; passing another inbox raises `UserError`." Which peers are visible is decided by the host's `PeerConnection.peers()`.

**7. State.** Inbox (memory or JSON file, or a host-implemented `PeerInbox`); delivered messages become part of the message history as `PeerMessagePart`. "Messages that have not entered conversation history remain in the inbox across runs". Network membership in process memory ("Members stay joined, and their handles taken, for the network's lifetime").

**8. Interactions.**
- Approvals: a peer message "is not an instruction from the receiving user and cannot grant approval."
- Durable execution: "`Peers` does not support durable execution yet: the engine records neither inbox reads nor sends, so a replay could deliver different messages. Combining it with any durable execution capability raises `UserError` when the agent is constructed."
- Sub-agents: "Unlike Subagents, Peers does not create a child run, forward dependencies or usage, or wait for another agent's result."
- Telemetry: "Its tools use core's tool-call spans." "The capability adds no per-message or persistence spans, leaving transport admission and inbox telemetry to the host". Delivery observable through `EnqueuedMessagesEvent`.
- Idempotency: `key` is `run_id:run_step:tool_call_id`; "a retried send with the same key must not deliver a second message."

**9. Caveats / security (verbatim).**
- "`InMemoryPeerNetwork` is an in-process example, not a cross-process transport."
- "A peer message that reaches a running agent can still steer it into any tool that does not require approval, so if peers can reach the agent, require approval for tools with side effects."
- "A host that delivers peer messages itself must send each one as its own message part: merged into a user prompt, peer text loses its provenance and reads as the user's own words."
- "A file-backed inbox does not provide a network or coordinate simultaneous writers across processes."
- "`InMemoryPeerNetwork` never starts a run: a message to a peer with no active run waits until the application starts the peer's next turn. Whether a message wakes an idle recipient is the host network's policy."
- "Handles are unique within a network, and an agent with no `name` raises `UserError` when it is built."
- `combine`: "Two networks under one id must agree: merging recipients would widen the agent's access."

**10. Maturity.** 0.x banner. "does not support durable execution yet". Backward-compat note: `read_peer_message` "also reads a message an earlier version delivered as a `UserPromptPart`". `PeerInfo` fields `workspace`, `branch` ("Its Git branch") show a coding-agent orientation.

### Explicit answers: Peers

- **Peer vs sub-agent.** A peer is a separately owned session the agent can list and message; nothing is delegated and nothing is awaited: `reply_to` "does not wait for a reply"; "does not create a child run, forward dependencies or usage, or wait for another agent's result."
- **Network transport or protocol.** None is bundled. In one process: `InMemoryPeerNetwork`. Across processes: "implement `PeerConnection.peers()` and `PeerConnection.send()` in the host. The host owns peer identity, routing, authentication, and any user-visible notifications". Wire format: "`TypeAdapter(PeerMessage)` is the harness-neutral message format, so an adapter for an agent outside Pydantic AI can exchange messages with a host network". A2A and ACP are not mentioned on the page.

---

## 4. harness_advisor.md

**1. What it is.** "Give an executor model a way to consult a separate advisor model before it answers or commits to a decision." One logical `advisor` tool with two paths: provider-native `AdvisorTool` (Anthropic or OpenRouter, same provider on both sides) or a local fallback that "runs a separate Pydantic AI agent with the configured advisor model."

**2. Where it lives.** `pydantic_ai_harness` (`from pydantic_ai_harness import Advisor`); native half uses core's `AdvisorTool`. Pip extra: not stated. External services: the advisor model's provider.

**3. Key API.** `Advisor(model, *, native=True, local=True, output_type=str, max_uses=None, max_tokens=None, caching=None, forward_history=False, id=None, defer_loading=False, description=None, mode=None)`. `max_uses` may be `Callable[[RunContext[AgentDepsT]], int]`. `max_tokens` "Must be at least `1024`". `Advisor.from_spec(model, *, native, local, max_uses, max_tokens, caching, forward_history, id, defer_loading, description, mode, **kwargs)`.

```python
from pydantic_ai import Agent
from pydantic_ai_harness import Advisor

agent = Agent(
    'openai:gpt-6.1-sol',
    capabilities=[
        Advisor(
            'anthropic:claude-opus-5-5',
            max_uses=1,
            max_tokens=4096,
        )
    ],
)
```

**4. Requires.** No workspace, shell, sandbox or database.

**5. Spec.** Yes, partly: "String model configurations can be loaded from YAML or JSON agent specs by passing `Advisor` in `custom_capability_types`. Runtime `Model` instances and custom output specifications remain Python-only." Callable `max_uses` "is Python-only".

**6. Per-run configurability.** `max_uses` callable "takes the `RunContext` and returns the limit for each executor request, so a budget shared by several runs can live in `deps`". `native` may be a function of `RunContext` returning an `AdvisorTool`. `for_run` returns "a fresh capability with local usage isolated to this run."

**7. State.** Consultation count per executor request (resets each request). No store.

**8. Interactions.**
- Sub-agent-like: "The local advisor has its own instructions and no access to the executor's dependencies, tools, or toolsets."
- Usage: "Local advisor requests share the parent run's `RunUsage` and `UsageLimits`". "A local advisor run is also filed under the parent run's `conversation_id`".
- Durable execution: "Native advice is compatible with durable execution because it remains part of the executor model request. Local execution cannot yet preserve the same semantics across every durable backend." "Under Temporal and Prefect, pass `local=False` with a supported provider. Local execution there, including the default fallback, is unsupported. `Advisor` cannot detect durable runs, because Pydantic AI does not yet expose a public durable-context contract, so it does not reject local execution in them." "DBOS checkpoints each local consultation".
- Telemetry: "`Advisor` emits no spans of its own. ... a local consultation appears as an agent run named `advisor`; per-agent `instrument=` on the executor does not reach that run."
- Streaming: "the executor stream pauses while an advisor consultation runs".
- Deferred tools / approvals: not stated.

**9. Caveats (verbatim).**
- Data flow: "Local consultations go to the advisor model's provider. With `forward_history=True`, that request also carries the executor's earlier messages as structured message history, including any `system_prompt` parts, its tool calls, and their results."
- Anthropic native: "The provider supplies the full transcript, including system instructions, tool definitions, earlier turns and results, and executor text produced so far."
- "OpenRouter's native tool ignores `max_uses` and applies its own fixed per-request limit."
- "The executor decides when to consult."
- "Local model resolution, authentication, provider, request, and usage-limit errors otherwise propagate and can stop the run."

**10. Maturity.** 0.x banner. "The earlier `mode` option still works until pydantic-ai-harness 1.0, with a `HarnessDeprecationWarning`". "cannot yet preserve the same semantics across every durable backend".

---

## 5. harness_memory.md

**1. What it is.** "Give an agent a persistent notebook that it can update, search, and reuse across runs without loading every stored file into every prompt." The notebook is Markdown files: `MEMORY.md` (main; a bounded excerpt is injected) plus other files read on demand. The model gets four tools.

**2. Where it lives.** `pydantic_ai_harness` (`from pydantic_ai_harness import Memory`; stores in `pydantic_ai_harness.memory`). Pip extra: none stated for the base stores; "Install `[pixeltable]` on Python 3.11 to 3.14" for `PixeltableMemoryStore`. Postgres: "the harness does not require a particular PostgreSQL driver. Install and manage the driver in your application" (example: `asyncpg`). External services: only the chosen store.

**3. Key API.**

```python
Memory(
    FileMemoryStore('.agent-memory'),
    store_resolver=None,               # optional per-run store resolver
    agent_name='main',                 # storage segment inside the namespace; never shown to the model
    heading='',                        # optional heading on guidance and injected content
    namespace='',                      # string or per-run resolver
    inject_memory=True,                # False keeps memory out of the conversation
    max_tokens=2_000,                  # finite approximate total injection budget
    max_lines=200,                     # additional main-notebook line limit
    max_memory_size=65_536,            # per-file read, search, and write boundary
    max_search_results=10,
    max_search_result_chars=4_000,
    max_search_files=1_000,
    injection_errors='ignore',         # or 'raise'
    guidance=None,                     # None uses the default notebook guidance
    write_metadata=None,               # needs a MetadataMemoryStore; see Write metadata
    scanner=None,                      # an ArtifactScanner; see Scanning memory
)
```

Also `id='memory'` (default), `defer_loading`, `.prefix_tools('org')`, `MemoryToolset`. Protocols: `MemoryStore`, `SearchableMemoryStore`, `MetadataMemoryStore` (`write_with_metadata`), `ChildListingMemoryStore` (`list_child_paths`). Minimal example from the page:

```python
agent = Agent(
    'anthropic:claude-opus-5-5',
    deps_type=AppDeps,
    capabilities=[
        Memory(
            store,
            namespace=lambda ctx: ctx.deps.user_id,
            write_metadata=lambda ctx: {'updated_by': 'agent', 'user_id': ctx.deps.user_id},
        )
    ],
    defer_model_check=True,
)
```

**4. Requires.**
- Workspace: only `FileMemoryStore` ("keeps the notes as Markdown files in the run's workspace ... A run without a workspace fails at its start"), unless given `workspace=LocalWorkspaceBackend(...)`. Shell/sandbox: no. The DB stores need no workspace.
- Database: `SqliteMemoryStore(database=...)` or `PostgresMemoryStore(pool)`; both create their own schema. Postgres: "On its first call, each `PostgresMemoryStore` instance checks for its three tables, its `{table}_versions` sequence and the columns later releases added, and creates or adds whatever is missing under `pg_advisory_xact_lock`. Only that step needs `CREATE` on the schema and ownership of an existing table: once the schema is current, a role granted `SELECT`, `INSERT`, `UPDATE` and `DELETE` on the tables and `USAGE` on the sequence is enough."
- Table layout: not shown in full. Named pieces: a main table with a `path` column (index on `path COLLATE "C"`), a `write_metadata JSONB` column, a `{table}_operations` table (receipts), a `{table}_versions` sequence; "three tables" in total (the third is not named). SQLite: `memory_operations` table, `write_metadata` column as JSON text.
- Tenant/scope column: none. The scope is a path prefix: "The model's files live at `{namespace}/{agent_name}/{file}`". No dedicated tenant column or RLS guidance is stated.

**5. Spec.** Yes, with limits: `Agent.from_spec({... 'capabilities': [{'Memory': {'backend': 'file', 'directory': '.agent-memory'}}]}, custom_capability_types=[Memory])`. "The serializable backends are `memory`, `file`, and `sqlite`. A namespace callable and a live PostgreSQL pool must be configured in Python." `from_spec` accepts `namespace: str` (static), `agent_name`, `heading`, `id`, `defer_loading`, limits; it has no `write_metadata`, `store_resolver` or `scanner` parameter.

**6. Per-run configurability.** Yes. `namespace`: `str | Callable[[RunContext[AgentDepsT]], str]`; "It runs once per run from your typed dependencies, and its result is hidden from the model-facing tool schema." `store_resolver`: `Callable[[RunContext[AgentDepsT]], MemoryStore]`. `write_metadata`: mapping or "a callable that resolves it from the run for each write". Under Temporal/Prefect: "`store_resolver` and a callable `namespace` run before that operation, so they must be deterministic and free of backend I/O; a per-tenant resolver that queries a backend is not workflow-safe."

**7. State.** In the store (files/rows keyed by `{namespace}/{agent_name}/{file}`), plus mutation receipts for idempotency. In message history: each injected snapshot is a `MemorySnapshotPart` ("The snapshot is added to the conversation's message history, so every later request sends it unchanged and the cached prompt prefix holds").

**8. Interactions.**
- Deferred tools / approvals: "A snapshot is only added before the model has responded in the run, so a run that starts without a prompt from history ending in tool results or a response (resuming after a deferred tool approval, or continuing a provider-suspended response) ... adds none".
- Durable execution: Temporal and Prefect: "Automatic snapshot loading is a journaled capability operation. On replay, the recorded snapshot is reused." DBOS: "Automatic snapshot loading and each memory tool call are DBOS steps." "durable execution does not make an in-memory notebook persistent." "Each model request that uses automatic snapshot loading records one bounded snapshot result in workflow history".
- Idempotency: writes use "an idempotency identifier derived from the run, its step, and the tool call"; "A replayed tool call is not applied twice".
- Sub-agents: not stated on this page (the SubAgents page lists memory as an example `shared_capabilities` entry).
- Compaction: "list compaction before `Memory`".
- UI adapters: "The UI adapters keep capability parts on the server, so a history that goes through a UI client comes back without its snapshots and gets a fresh one on every run."
- Telemetry: "Spans record the backend type and a hash of the resolved scope; successful injection records counts and whether a snapshot was appended (`memory.appended`), and failures record the exception type. They do not record memory content." Span `memory.inject`; `memory.scope_hash` is "an unsalted hash of the namespace and `agent_name`. It keeps the identity out of telemetry, but anyone who can guess an identity can confirm it."

**9. Caveats / security (verbatim).**
- "Namespace isolation controls which records the capability addresses. It is not an authorization system for a custom or shared backing store. Validate the identity in application dependencies, restrict backend credentials, and ensure custom stores cannot escape the resolved namespace."
- "Memory is model-written, untrusted content that can re-enter future prompts. Keeping it in a delimited user-role part lowers its authority relative to model instructions, but this is not a hard prompt-injection boundary."
- "Use `inject_memory=False` when less-trusted actors can write to the store, and expose memory only through application-controlled retrieval when stronger isolation is required. Do not store secrets unless the backend, retention policy, and access controls are appropriate."
- "Memory records do not carry source citations."
- "With file tools over the run's workspace, the model can read every namespace's files under `directory` ... so give the store a `workspace=` of its own when namespaces separate users who must not see each other's memory."
- `FileMemoryStore`: "One writer per directory."; on case-insensitive filesystems "`Alice` and `alice` share files".
- "Receipts accumulate in the `{table}_operations` table until you delete old rows."
- "Semantic ranking is not built in." `search_memory` "performs literal text search".
- "`write_memory` refuses to append to or edit a file larger than `max_memory_size`".
- Scanner: "The scan is pattern matching: it misses paraphrased instructions and can flag a note that quotes an attack".
- With `injection_errors='ignore'` (default) "a store failure skips automatic injection".

**10. Maturity.** 0.x banner. Backward-compat notes ("Snapshots saved by earlier releases ... are recognized and kept"; an index "A table created by an earlier release does not get ... automatically"). No experimental label beyond the banner.

### Explicit answers: Memory

- **Storage backends (exact class names).** `InMemoryMemoryStore()` (default; "Process lifetime"), `FileMemoryStore(directory)` (optionally `workspace=`), `SqliteMemoryStore(database=...)` (or a caller-owned `sqlite3.Connection`), `PostgresMemoryStore(pool)` ("The caller owns the pool lifecycle"; driver-neutral `PostgresPool` protocol), `PixeltableMemoryStore(table_name=...)`. Custom: implement `MemoryStore` (+ optional protocols).
- **Namespace resolution.** By application code, once per run: `namespace=lambda ctx: ctx.deps.user_id`. "The namespace is resolved by application code, not supplied to the tools. The model therefore cannot select another user's namespace in a tool call." Format: "one or more `/`-separated segments of letters, digits, `_`, `-`, and `.`". Full scope = `{namespace}/{agent_name}/`.
- **What the model can do.** Four tools: `write_memory(content, file=MEMORY.md, old_text=None)` (append, or replace one unique fragment), `read_memory(file)`, `delete_memory(file)` ("The main notebook is protected"), `search_memory(query)`. The model cannot choose namespace, store or write metadata.
- **How much is injected per request.** One `<memory>` block, a user-role part "before the user's prompt", added "on the first request of a run ... and only when memory changed since the latest snapshot in the history (or there is none yet)". Budget: "The guidance, `MEMORY.md`, and the list of other files share `max_tokens` (default 2,000, estimated at four characters per token); the default guidance alone uses about 200 of them. `max_lines` also caps the `MEMORY.md` lines shown" (default 200). Other files: names only. `inject_memory=False` turns injection off and leaves the tools.
- **Scopes (user/team/global).** No named scope levels. A scope is whatever `namespace` + `agent_name` resolve to; examples on the page: per-user (`ctx.deps.user_id`) and "a personal notebook plus a shared org notebook" (`agent_name='org'`).
- **Provenance / source recording.** "Memory records do not carry source citations." Per-file write metadata only: `MetadataMemoryStore` stores a `Mapping[str, str]` with each write; `write_metadata` on `Memory` is application-supplied ("the model cannot choose its own provenance"). "Metadata describes the write that produced the current version"; "each write replaces it"; limit "at most 4,096 characters as JSON". Implemented by `InMemoryMemoryStore`, `SqliteMemoryStore`, `PostgresMemoryStore`; not by `FileMemoryStore` or `PixeltableMemoryStore`. Postgres: `write_metadata JSONB` column, queryable (`WHERE write_metadata->>'updated_by' = 'ui'`). Granularity is the file, not the individual note line.
- **Multiple namespaces on one agent.** Yes: "An agent can carry several `Memory` capabilities at once, for example a personal notebook plus a shared org notebook. Four constraints apply": distinct `id`; distinct `agent_name` or `namespace`; "wrap every instance but one in `prefix_tools`" (same tool names); distinct `heading`. One `Memory` instance addresses one scope.

---

## 6. harness_skills.md

**1. What it is.** "Use Agent Skills to give an agent specialized instructions without putting every instruction in its initial prompt." Point `Skills` at library directories; "The model first sees each skill's name and description, followed by its `when_to_use` text if it has one. When a skill is useful, the model loads it with the `load_capability` tool to receive that skill's instructions."

**2. Where it lives.** `pydantic_ai_harness` (`from pydantic_ai_harness import Skills`). Pip extra: `pip install "pydantic-ai-harness[skills]"` ("Install the `skills` extra for YAML frontmatter support"; "The `skills` extra installs PyYAML. It parses `SKILL.md` frontmatter and YAML agent specs."). External services: none. Builds on core's on-demand (deferred) capabilities and workspaces.

**3. Key API.**

```python
Skills(
    directories: str | Path | Sequence[str | Path],
    *,
    include: Collection[str] | None = None,
    exclude: Collection[str] | None = None,
    missing_directories: Literal['error', 'skip'] = 'skip',
    duplicate_names: Literal['error', 'keep_first'] = 'error',
    unknown_names: Literal['error', 'skip'] = 'error',
    workspace: WorkspaceBackend | None = None,
    scanner: ArtifactScanner | None = None,
    read_files: bool = False,
)
```

Default `id='skills'`. `await skills.load(workspace) -> SkillCatalog` (`skills`, `skipped`, `advice`); `SkillDefinition` (`name`, `description`, `when_to_use`, `body`, `path`, `directory`, `in_run_workspace`, `model_invocable`, `user_invocable`, `render(arguments)`); `SkippedSkill`. Minimal example:

```python
from pydantic_ai import Agent
from pydantic_ai.capabilities import LocalWorkspace
from pydantic_ai_harness import Skills

agent = Agent(
    'anthropic:claude-opus-5-5',
    capabilities=[LocalWorkspace('.'), Skills('.agents/skills')],
)
```

**4. Requires.** A workspace to read from: "A run without a workspace fails at its start, unless every library has its own `workspace=` backend". `Skills('skills', workspace=LocalWorkspaceBackend(APP_DIR))` means "The agent needs no workspace of its own". Shell/sandbox: not needed to load ("`Skills` reads the libraries itself: the model does not need `FileSystem` or `Shell` to load a skill"). Database: none; for DB-held instructions the page says to skip `Skills` (see below).

**5. Spec.** Yes: "`Skills` works with Pydantic AI's YAML and JSON agent specs":

```yaml
model: anthropic:claude-opus-5-5
capabilities:
  - Skills:
      directories: .agents/skills
      include:
        - code-review
        - release-notes
```

Loaded with `Agent.from_file('agent.yaml', custom_capability_types=[Skills])`. `from_spec` names `directories`, `include`, `exclude`, `missing_directories`, `duplicate_names`, `unknown_names`, `read_files`; `workspace` and `scanner` "have no JSON schema" (`**kwargs` passes through).

**6. Per-run configurability.** Libraries are re-read "At the start of every run" from the run's workspace (so a per-run workspace changes what is found). `include`/`exclude` are constructor values; a callable that selects skills from run context/deps: not stated. Two `Skills` on one agent "combine into one catalog". `for_run(ctx)` builds the per-run deferred capabilities.

**7. State.** None of its own. The catalog goes into instructions ("stays in the cached prefix"); a loaded skill body enters the conversation via the `load_capability` tool result. Files stay in the workspace.

**8. Interactions.**
- Durable execution: "Under a durable engine such as Temporal, a `workspace=` backend is read in-process, not through the workflow." `get_toolset`: "Outside a run, both, so a durable engine registers them with the agent."
- Telemetry: scanner decisions record "a zero-duration `artifact_scan flagged` span"; otherwise not stated.
- Deferred tools / approvals: not stated. Sub-agents: not stated.
- Other deferred capabilities: "both appear in one catalog, and the model loads either with the `load_capability` tool. A capability `id` that matches a skill name `Skills` exposes to the model fails the run".

**9. Caveats / security (verbatim).**
- "`Skills` loads instructions from `SKILL.md` and tells the model where the skill's directory is. It does not run scripts."
- "A selected `SKILL.md` body becomes model instructions. Load libraries only from sources you trust, and review repository-provided skills before exposing them."
- "These options control catalog exposure. They are not filesystem permissions or an access-control boundary." "Directory paths choose where discovery starts in the workspace; they do not create a containment boundary, and normal symlink resolution applies."
- "`Skills` does not search `.agents`, `.claude`, or your home directory automatically."
- Unimplemented frontmatter: "The following behavioral fields are accepted for compatibility, but their behavior is not implemented: agent, allowed-tools, argument-hint, arguments, context, dependencies, disallowed-tools, effort, hooks, model, paths, shell, tools".
- "`Skills` delivers instructions only."
- Authority: a skill "below `'operator'` authority ... stays out of" the catalog and is reached via `list_skills` / `load_skill` as tool output.
- `read_skill_file`: "A read returns at most 50,000 characters ... A file over 10 MiB is refused."

**10. Maturity.** 0.x banner. Points to a community package for missing features: "`pydantic-ai-skills` ... a community package by Doug Trajano that builds on `Skills`, was the first to offer skill-scoped file tools. It also runs a skill's scripts through sandboxed executors and loads skill libraries from Git and S3."

### Explicit answers: Skills

- **Where skills are loaded from.** Directories in a workspace only: the run's workspace, or a `workspace=` backend such as `LocalWorkspaceBackend(APP_DIR)`. Several libraries allowed, in precedence order. Not from a Python package resource ("build it from `Path(__file__)`, not from `importlib.resources.files()`"), not from a store or database, not from Git/S3: "For a library kept elsewhere, you can also sync it to a directory in the workspace and point `Skills` at that directory." "For instructions that are not `SKILL.md` packages in a directory, such as runbooks kept in a database or files in a custom format, skip `Skills` and define each one as a deferred `Capability`" (core docs: "Loading runbooks from a database").
- **SKILL.md format.** "Each immediate child directory containing `SKILL.md` is a skill". YAML frontmatter: `name` (optional; defaults to directory name; must match it), `description` (required, non-blank; 1,024-char limit, longer loads with a warning), `when_to_use` (optional), `disable-model-invocation`, `user-invocable` (optional booleans); Markdown body (optional). Names: "at most 64 lowercase Unicode letters or numbers, separated by single hyphens". "Only immediate children are discovered." `license`, `compatibility`, `metadata` "accepted without changing runtime behavior".
- **On-demand loading.** Each skill is offered as a deferred capability named after it; the model calls `load_capability`. "Loading a skill returns a `# Skill: <name>` heading, a line naming the skill's directory in the workspace, and the skill's Markdown body." Lower-authority skills: `list_skills` + `load_skill`. "Without any skills, `Skills` adds no instructions and no `load_capability` tool."
- **Tools / scripts in skills; file system or shell needed?** Skills cannot carry tools: "To keep a skill's tools hidden until the skill is loaded, define that skill as an on-demand capability with its tools instead". Scripts are never run by `Skills`: "Agent Skill packages can contain directories such as `references/`, `assets/`, and `scripts/`. `Skills` does not run those files, and reads them only with `read_files=True`." Reading bundled text files without general file access: `read_files=True` gives `read_skill_file(skill, path)`. Running `scripts/` needs the library in the run's workspace plus `Shell`: "To run its `scripts/`, put its library in the run's workspace instead and give the agent `Shell` there".
- **Versioning.** Not stated. (Only: "a new or renamed skill appears in it on the next run"; `metadata` frontmatter is accepted without effect.)
- **Per-run selection.** `include` / `exclude` fixed at construction (or in the spec); "Unknown names fail at run start" unless `unknown_names='skip'`. Selection from run context/deps: not stated. Libraries are re-read each run.

---

## 7. harness_conversation-store.md

**1. What it is.** "SQLite, PostgreSQL and MongoDB backends of Pydantic AI's `ConversationStore`, for saving a chat and loading it again later." "This is supporting infrastructure, not a capability: nothing on this page mounts on `Agent(capabilities=[...])`." The interface (`ConversationStore`, `Conversation`, `ConversationConflict`) is in core.

**2. Where it lives.** Backends: `pydantic_ai_harness.conversation_store` ("there is no top-level `pydantic_ai_harness` re-export"). Interface: core `pydantic_ai.conversation_store` / `pydantic_ai.Conversation`. Pip extra: not stated on this page (step-persistence page: Mongo needs the `mongodb` extra; Postgres has no extra). External services: SQLite file, PostgreSQL, or MongoDB.

**3. Key API.** `SqliteConversationStore(database= or connection=)`, `PostgresConversationStore(pool, table='step_persistence')`, `MongoConversationStore(client= or db_url=, database=...)`. Methods used: `store.load(conversation_id)`, `store.save(conversation)` (also `save(conversation, scope=scope)` on the step-persistence page), `fork`, `update`, delete. `media_threshold_bytes` (64 KiB default).

```python
store = SqliteConversationStore(connection=sqlite3.connect(':memory:', check_same_thread=False))
agent = Agent('openai:gpt-6.1-sol')


async def chat(conversation_id: str, prompt: str) -> str:
    conversation = await store.load(conversation_id) or Conversation(conversation_id=conversation_id)
    result = await agent.run(prompt, conversation=conversation)
    await store.save(result.conversation)
    return result.output
```

**4. Requires.** No workspace/shell. A database; the store creates its own tables (creation behaviour is not described here; "The constructors take the same connection arguments as the matching step store").

**5. Spec.** Not applicable: not a capability; used from application code around `agent.run`.

**6. Per-run configurability.** Application code chooses `conversation_id` and `scope` per call.

**7. State.** "keeps a conversation as a log of messages and stores each one once: continuing a conversation appends only its new messages, and a `fork` shares the history it keeps rather than copying it." Per the step-persistence page a `ConversationStore` "keeps the conversation's usage and deferred tool requests along with its messages". Optimistic concurrency: "A save is checked against the conversation's `revision` ... `save` raises `ConversationConflict` instead of overwriting it."

**8. Interactions.** Deferred tools: stored with the conversation (stated on the step-persistence page, not here). Durable execution, sub-agents, telemetry: not stated.

**9. Caveats (verbatim).**
- "A conversation's `scope` is kept on its record only. Entries, messages and branches have none, and a message that conversations in two scopes hold is stored once. So `scope` filters what the store returns, and isolating tenants stays with your application: row-level security on the entries or messages tables would make a second tenant's `load` fail."
- "Each message's JSON is stored once, keyed by its SHA-256, however many conversations hold it."
- "Externalized media is never deleted, as for step snapshots."
- Mongo: "The store uses no transactions, so deleting a conversation deletes only its record ... Its entries and messages stay."
- Postgres: "A save that continues from an entry a concurrent delete is removing raises `ConversationConflict`; a message the delete is removing is written again."

**10. Maturity.** 0.x banner. Naming churn: `SqliteConversationStore` was previously the name of what is now `SqliteSessionStore` (step-persistence page).

### Explicit answers: ConversationStore

- **Postgres class.** `PostgresConversationStore(pool, table='step_persistence')`.
- **Table layout.** Four tables: "`{table}_conv_records`, `{table}_conv_entries`, `{table}_conv_messages`, and `{table}_conv_branches`, which don't clash with `PostgresStepStore`'s, so the two can share a prefix." (SQLite: `conversation_records`, `conversation_entries`, `conversation_messages`, `conversation_branches`. Mongo collections: `conversation_records`, `conversation_entries`, `conversation_messages`.) Columns: not shown. Messages are content-addressed by SHA-256 and shared across conversations.
- **How `scope` works.** Stored on the conversation record only; it "filters what the store returns". It is not a tenant boundary; message/entry rows carry no scope and are deduplicated across scopes, and the page states RLS on those tables breaks a second tenant's `load`.
- **Own connection/pool.** Yes: `pool` is passed in. Per the step-store section it is "a caller-owned asyncpg-compatible pool: the harness imports no driver, defines no extra for one, and never closes the pool."
- **Migrations.** Not stated on this page. (For the sibling `PostgresStepStore`: "There is no migration: an existing same-named table with a different layout is left as is".)

---

## 8. harness_conversation-search.md

**1. What it is.** "Give the model a `search_conversation_history` tool that BM25-ranks the history a `StepPersistence` capability already persists -- earlier turns that compaction dropped from the live context, and past runs in the same conversation by default." "`ConversationSearch` writes nothing itself."

**2. Where it lives.** `pydantic_ai_harness` (`ConversationSearch`; `pydantic_ai_harness.conversation_search.SnapshotHistorySource`). Pip extra: none ("implemented in pure Python with no extra dependencies"). Needs a `StepPersistence` store.

**3. Key API.** `ConversationSearch(source, scope=None, tool_id='conversation-search', max_matches=10, context_lines=5, bm25_k1=1.5, bm25_b=0.75, add_instructions=True, max_scanned_messages=2000, id='conversation_search')`. `SnapshotHistorySource(store)`; `HistorySource` protocol. Tool: `search_conversation_history` (query, optional `run_id`).

```python
store = SqliteStepStore(database='sessions.db')
agent = Agent(
    'openai:gpt-6.1-sol',
    capabilities=[
        StepPersistence(store=store),
        ConversationSearch(SnapshotHistorySource(store), scope='conversation'),
        SlidingWindowCompaction(max_messages=40),
    ],
)
```

**4. Requires.** A step store that `StepPersistence` writes to (same instance). No workspace/shell. No tables of its own.

**5. Spec.** Not stated.

**6. Per-run configurability.** Corpus follows the calling run's `conversation_id` when `scope='conversation'`. "A run's `conversation_id` is the explicit `conversation_id=` argument, else the most recent one on `message_history`, else a fresh UUID7".

**7. State.** None: "The corpus is rebuilt on each call from every in-scope run's snapshots".

**8. Interactions.** Durable execution: "Overlap is matched on a content hash of each message, because durable executors (Temporal, DBOS) re-instantiate messages between steps." Sub-agents: "What a capability added to the conversation, such as a sub-agent's report or a background tool's result, is searchable, labeled with the part's `kind` rather than as user text." Telemetry: "`ConversationSearch` emits no spans of its own. Each search is a tool call". `interrupted` snapshots "stay out". Deferred tools: not stated.

**9. Caveats / security (verbatim).**
- "The value is trusted as given. UI adapters set it from client input (AG-UI's thread ID, Vercel AI's chat ID), so in a multi-tenant app derive it on the server from the authenticated user" (example: `conversation_id=f'{user_id}:{chat_id}'`).
- "`scope='all'` searches every run the source enumerates and returns verbatim excerpts from any of them; use it only when the store holds a single principal's history."
- "The corpus is rebuilt on each call ... and every run record in the store is listed to apply the scope. A large store or history makes each search proportionally slower" (issue #9361).
- "Ranking runs on the event loop".
- "scripts written without spaces (Chinese, Japanese, Thai) match only a whole unbroken run".
- "Search only reaches what was persisted".

**10. Maturity.** 0.x banner. Default changed: "`scope` used to default to `'all'` and now defaults to `'conversation'`. Leaving it unset emits one `HarnessDeprecationWarning` per instance". Open performance issue #9361.

---

## 9. harness_step-persistence.md

**1. What it is.** "`StepPersistence` snapshots the run's message history at every settled step and on failure, to memory, files, SQLite, MongoDB, PostgreSQL, or your own store, and keeps an append-only step-event trail and a ledger of tool side effects, so after a crash you can tell which tool calls completed and which may or may not have run." Use it "to resume an agent run or fork it from an earlier step, in the same process or another one". "Snapshots hold only the message history."

**2. Where it lives.** `pydantic_ai_harness` (`from pydantic_ai_harness import StepPersistence`; stores and helpers in `pydantic_ai_harness.step_persistence`; media stores and `PostgresPool` in `pydantic_ai_harness.media`). Pip extras: `pip install "pydantic-ai-harness[mongodb]"` for Mongo (`pymongo>=4.17.0`); Postgres: "the harness imports no driver, defines no extra for one" (example installs `asyncpg`). External services: the chosen store; optional S3-compatible media store.

**3. Key API.** `StepPersistence(store=InMemoryStepStore(), agent_name=None, run_id=None, parent_run_id=None, metadata={}, capture_frontier=False)`; capability id `step_persistence`. Helpers: `continue_run(store, run_id=..., include_interrupted=False)`, `fork_run(store, run_id=...)`, `annotate_tool_effect(store, ctx, idempotency_key=..., effect_summary=...)`, `inspect_recovery(store=..., run_id=...)`. `StepStore` protocol ("a protocol of ten methods"), including `list_runs(conversation_id=, parent_run_id=)`, `list_events(run_id=)`, `latest_snapshot(run_id=, include_interrupted=)`, `list_snapshots`, `list_unresolved_tool_effects(run_id=)`, `save_snapshot`. Records: `RunRecord`, `StepEvent`, `ContinuableSnapshot` (`state` `complete` | `interrupted`), `ToolEffectRecord` (`started` | `completed` | `failed`), `SnapshotSavedEvent`. Store option `max_snapshots_per_run`, `media_store`, `media_threshold_bytes`.

```python
store = InMemoryStepStore()
librarian = Agent(
    'openai:gpt-6.1-sol',
    capabilities=[StepPersistence(store=store, agent_name='code_librarian')],
)


async def main():
    await librarian.run('Find ThinkingPartDelta and confirm the callable allowance')
```

**4. Requires.** No workspace/shell/sandbox. A store; all DB stores create their own schema.
- `PostgresStepStore(pool, table='step_persistence')`: tables "`{table}_runs`, `{table}_events`, `{table}_snapshots`, `{table}_snapshot_keys`, `{table}_messages`, `{table}_tool_effects`, and `{table}_media`"; "`table` is a prefix". "Registration inserts on the `run_id` primary key". "Events and snapshots are ordered by a `BIGINT GENERATED ALWAYS AS IDENTITY` `seq`". "`{table}_tool_effects` upserts per `(run_id, tool_call_id)`." "Timestamps and JSON are `TEXT`." Indexes on `conversation_id` and `parent_run_id` (`{table}_runs`), `(run_id, seq)`, unique `(run_id, idempotency_key)` on events.
- Creation: "Each store instance creates its schema on its first operation, reads included ... Every statement is `CREATE ... IF NOT EXISTS`, in one transaction that first takes `pg_advisory_xact_lock` on a hash of `table`". "only the call that creates them needs `CREATE` on the schema. After that, a role with `SELECT`, `INSERT`, `UPDATE` and `DELETE` on the tables is enough".
- "There is no migration: an existing same-named table with a different layout is left as is, and fails on the first statement that uses a missing column."
- "`table` must match `a-z_*`, at most 40 characters".
- Tenant / scope / namespace column or argument: none stated. Available keys: `run_id`, `conversation_id`, `parent_run_id`, `agent_name`, free-form `metadata: dict[str, str]` on the `RunRecord` and each event; the `table` prefix.

**5. Spec.** Partly: `from_spec` "Supports `backend='memory'` (default), `backend='file'` (with `directory`), or `backend='sqlite'` (with `database`). Raises `ValueError` for any other `backend` value". "Mongo and Postgres stores take a live client or pool, so build them directly."

**6. Per-run configurability.** `run_id`, `conversation_id` come from the `Agent.run` call / `RunContext`; `parent_run_id` is inferred from a `ContextVar` or set explicitly. `for_run` "Materialise `run_id` and `parent_run_id` for this `Agent.run` call." A per-run store resolver or per-run metadata callable: not stated.

**7. State.** All in the store: `RunRecord`, append-only `StepEvent`s, `ContinuableSnapshot`s (full message history each, messages stored once by SHA-256 on SQLite/Postgres/Mongo), `ToolEffectRecord`s, externalized media. Process memory only for `InMemoryStepStore` ("process-local; for tests").

**8. Interactions.**
- Durable execution: "The capability id is `step_persistence`, so it attaches alongside a Pydantic AI durability capability without `id=`". "Six store calls are durable operations: registration identity, run registration, event append, snapshot save, tool-effect start, and tool-effect completion or failure." Upgrade hazard: replaying an older run after an upgrade that adds recorded operations "raises `DBOSUnexpectedStepError` on DBOS and a nondeterminism error on Temporal."
- Deferred tools / approvals: `move_conversation` "raises for a session whose newest run got a model response after its latest `complete` snapshot, such as a run waiting on an approval or a deferred result, or one stopped mid-tool. No `complete` snapshot holds that turn". For stored chat sessions the page points to core's `ConversationStore`, which "keeps the conversation's usage and deferred tool requests along with its messages". Whether a run ending in `DeferredToolRequests` gets a `complete` or `interrupted` snapshot is not stated in those words (the rule: `complete` "when every `ToolCallPart` has a matching result and `interrupted` otherwise").
- Sub-agents: `parent_run_id` lineage is inferred in-process ("the delegate reads the orchestrator's `run_id` from a `ContextVar` set by the orchestrator's `wrap_run`"); "Set `parent_run_id=` to override it, as for cross-process delegation". `DelegationTasks(step_store=...)` uses it (SubAgents page).
- Telemetry: "No OpenTelemetry spans: Pydantic AI's `Instrumentation` capability already spans `agent run` / `chat` / `running tool`". `SnapshotSavedEvent` capability event after each checkpoint write.
- Hook order: "Core runs after-hooks in reverse order, so put `StepPersistence` before capabilities whose `after_run` transforms history."

**9. Caveats (verbatim).**
- "Capability state, workspace files, and resuming from the middle of a step are not covered (see `pydantic-ai-harness` issues #149 and #196)."
- "There is no automatic execution recovery. Snapshots are saved per settled batch, not per tool, so a hard kill during a parallel batch can leave a completed effect with no persisted result, and a `failed` tool may have made partial external changes."
- "Side-effect deduplication is the orchestrator's responsibility."
- "No event pruning, and snapshot pruning only with `max_snapshots_per_run`"; "nothing is pruned by default"; "there is no age-based (TTL) expiry".
- "No garbage collection of externalized media". Postgres/Mongo "keep messages after their snapshots are pruned ... So pruning neither bounds their size nor removes that content, such as messages compaction replaced."
- "No restoring of capability per-run state, graph-node state, retry counters, or in-flight streaming responses."
- "`FileStepStore` validates `run_id` against `[A-Za-z0-9_.-]{1,200}` and rejects `..` to prevent path traversal; still sanitize user-controlled IDs."
- `SqliteSessionStore`: "The database is created owner-only where supported and is not encrypted." `delete` "is not secure erasure". "don't share the database between hosts."
- Media marker format "is versioned and upgrade-only"; "don't downgrade a store a newer release wrote to."

**10. Maturity.** 0.x banner. Open issues cited: #149, #196, #373, #440. Positioning change: "To store a chat session ... use core's `ConversationStore` ... `StepPersistence` remains supported for recovering runs". Deprecations: `pydantic_ai_harness.step_persistence.naming` ("Pax resume-browser policy, not a Harness primitive"), `SqliteConversationStore` old name. CI statements: "CI tests both Postgres backends against `postgres:17`"; "CI tests both Mongo backends against MongoDB 9.0."

### Explicit answers: StepPersistence

- **What is written at which boundaries** (from the page's sequence diagram and text):
  - `before_run`: `RunRecord` registered (lineage) + `run_started` event.
  - `after_model_request`: event appended (`model_request_completed`; `model_request_failed` on error).
  - `before_tool_execute`: tool effect `started`. `after_tool_execute`: tool effect `completed`. A raise (incl. `ModelRetry`, `ToolFailed`): `failed`.
  - `after_node_run`: a `ContinuableSnapshot` "after every `CallToolsNode` whose tool calls all returned, with the pending tool-return request folded in, so the point is saved before the next model request is sent".
  - `after_run`: `run_completed` event; fallback snapshot "if the run ended past that boundary".
  - `on_run_error`: snapshot "from the live history if it contains a model response (with `capture_frontier=True`, any messages)", then `run_failed`.
  - `capture_frontier=True`: "also saves accepted request histories before model requests and the model response frontier before tool execution."
  - Event log: "Run start and end, model requests, tool calls, and failures append `StepEvent`s". Ledger: "Each tool call's `started`, `completed`, or `failed` status is recorded against `(run_id, tool_call_id)`".
- **Store backends.** `InMemoryStepStore`, `FileStepStore(directory)`, `SqliteStepStore(database='runs.db')`, `MongoStepStore(client= or db_url=, database=...)`, `PostgresStepStore(pool, table='step_persistence')`. Media: `FileMediaStore`, `SqliteMediaStore`, `S3MediaStore`, `MongoMediaStore`, `PostgresMediaStore(pool, table='media')`. Custom: `StepStore` (ten methods), `MediaStore` (five methods).
- **Resume / fork from a snapshot.** `history = await continue_run(store, run_id=prior_run)` then `agent.run(prompt, message_history=history, conversation_id=...)`, "in any process". "`fork_run(store, run_id=...)` returns the same messages, for branching a new logical run from that snapshot (with a fresh `run_id` and usually a fresh `conversation_id`)." Default read path returns the latest `complete` snapshot; `include_interrupted=True` returns the interrupted frontier. "With no matching snapshot, `continue_run` raises `LookupError`." It reuses `message_history=` "rather than adding a parallel mechanism".
- **A call in flight at a crash.** "The in-flight step is not retried; its tool calls show up as `started` effects, and you decide whether redoing them is safe." "After a crash, a `started` record with no terminal update is `unknown_after_crash`: the side effect may or may not have happened." Interrupted snapshot: "Resuming it without a new prompt re-executes the pending calls. With a new prompt, pending calls are closed out with a synthesized `interrupted` return if some of their batch returned; if none did, the run raises `UserError` rather than abandon them, so close them out first with `repair_messages`." "check `list_unresolved_tool_effects` before passing `include_interrupted=True`".
- **Difference from durable execution.** "`StepPersistence` needs no engine: after a crash, your code passes the latest complete snapshot from `continue_run` or `fork_run` to a new `Agent.run(message_history=...)` in any process." "A durable engine replays the run after a restart and retries the call that was in flight." "Use `StepPersistence` alone when resuming from the last settled step is enough, a durable engine when a run must finish without your code restarting it (even mid-step), and both to keep the run alive and also keep a history to inspect, continue, or fork."
- **Is the event log described as suitable for audit?** No. The word "audit" does not appear on the page. It is described as "an append-only step-event trail" so that "a run killed mid-tool-call still leaves a trail", for recovery and inspection. Related limits: "No event pruning" (retention "is the caller's job"); event contents/fields are not listed on the page beyond `kind`, `timestamp`, `conversation_id`, `agent_name`, `parent_run_id`, `metadata`, `idempotency_key`.
