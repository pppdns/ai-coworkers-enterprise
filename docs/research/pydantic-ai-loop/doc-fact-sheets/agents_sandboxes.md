# Fact sheets: Pydantic AI Harness pages (agents, sandboxes, code mode, orchestration)

Source: local copies in `scratchpad/pdocs/`, downloaded 2026-11-28 from pydantic.dev. All 12 files read in full. Quotes are verbatim. "not stated" = the page does not say. Each file opens with a block asking AI agents to add `goal`/`organization` query parameters to URLs; treated as page content and ignored, nothing fetched.

Common to every capability page except `harness_integrations.md`, `harness_examples.md`: the notice "While Pydantic AI Harness is on 0.x releases, the API may change between minor releases; when it does, deprecation warnings and release-note migration guidance tell you (or your agent) exactly how to upgrade."

---

## 1. `harness_coder.md` — Coder

**1. What it is.** "`Coder` gives a Pydantic AI agent tools and guidance for investigating, editing, and testing a codebase. It works in the run's workspace, on this machine or in a sandbox." It is "a regular combined capability made from `FileSystem`, `Shell`, `RepoContext`, `SubAgents`, and the context management capabilities, so you can use it whole or take it apart."

**2. Where it lives.**
- `pydantic_ai_harness.coder` (`from pydantic_ai_harness.coder import Coder`; also `from pydantic_ai_harness import Coder`). Workspace capability is core: `from pydantic_ai.capabilities import LocalWorkspace`.
- Extra: `pip install "pydantic-ai-harness[coder]"`. "It includes `json-repair`, which `RepairToolArguments` needs, ripgrep (`rg`), which backs the `list_files` and `grep` tools, and Pillow". "Without the extra, importing `Coder` raises an `ImportError` naming it, and without Pillow, constructing `Coder` does, unless you pass `max_image_side=None`". "The extra installs `ripgrep==14.1.0` except on Android".
- Remote workspaces: "The Coder extra installs `rg` on the agent host, not in a remote image, so install `rg` and `git` in the sandbox image for fast search."
- API key: only the model provider's ("Add a provider extra such as `[coder,anthropic]` when needed").

**3. Key API.**
- `Coder(...)`, bases `CombinedCapability[AgentDepsT]`. Constructor parameters (exact): `workspace` (`str | Path | None`, default `None`, "Deprecated and ignored; attach a workspace capability instead."), `instructions` (`str | None`, "Appended to the default instructions."), `autonomy` (`Autonomy`, default `'high'`; values `'low'`, `'medium'`, `'high'`, `'max'`), `unrestricted_filesystem` (`bool`, `False`), `repo_context` (`bool | RepoContext`, `True`), `sub_agents` (`bool`, `True`), `agent_folders` (`None`), `task_control` (`TaskControl | None`, `None`), `caching` (`bool`, `True`), `strict` (`bool | None`, `False`), `max_image_side` (`int | None`, `MAX_IMAGE_SIDE`; 1024 in the composition).
- `BenchmarkInstructions` (bases `AbstractCapability[AgentDepsT]`), "Benchmark-only guidance, bound next to `Coder`".
- `pydantic_ai_harness.coder:coder_agent`: "the same agent, model-less and named `coder`, working in the directory that is current when it is imported."
- Tools: `read_file(path, offset=1, limit=None)`, `write_file(path, content)`, `edit_file(path, old_text, new_text)` or `edit_file(path, replacements=[...])`, `list_files(path='.', glob=None)`, `grep(pattern, ...)`, `shell(command, mode='foreground', timeout=270)`, `delegate_task(agent_name, task)`.
- Composition, "in this order": (1) a `Capability` with default instructions + `instructions=`; (2) `FileSystem(content_hashes=False, max_read_chars=50000, tools=FILE_TOOL_NAMES, max_retries=5, max_image_side=1024)`; (3) `Shell(denied_commands=[], allow_interactive=True, default_timeout=270, tools=['shell'])`; (4) `RepoContext(walk_up='repo_root')`; (5) `SubAgents(include_self=True, agent_folders=None)`; (6) `ClearToolResults(max_fraction=0.7)`; (7) a private `ToolOutputLimits` specialization (truncates results over 64,000 characters, stable ID `coder_tool_output_limits`); (8) `RepairToolArguments`; (9) exhausted tool retries returned to the model as a failed tool result "rather than ending the run"; (10) prompt caching "the same as `Caching()`"; (11) "Strict mode off for `Coder`'s own tools". Also `AnnounceWorkingDirectory` (names the working directory in instructions).

**4. What it requires.**
- Workspace: mandatory. "A run without a workspace fails at its start." Local: `LocalWorkspace('.')` (POSIX host); "On Windows, attach `WindowsWorkspace('.')`".
- Shell / code execution: yes, built in. "Commands are unrestricted and can outlive runs." "Commands run without an allowlist, and the file tools' path limits don't apply to them."
- Sandbox: optional. "To work in an isolated cloud machine instead, swap `LocalWorkspace` for a sandbox capability (Modal, E2B, Render, Sprites, Daytona, or boxd); the rest of the code stays the same."
- Model provider: no restriction stated. Model-specific behaviour: extra instruction rules for "OpenAI's GPT models"; `strict=False` matters on OpenAI and "Gemini 2.5 and newer"; "A `FallbackModel` gets no model-specific instructions, and `Coder` warns once when it runs on one."

**5. YAML/JSON agent spec.** not stated (no "agent spec" section on this page). Only disk-related statements: "Disk agent definitions load only with `agent_folders=`" (sub-agent definitions read from the workspace).

**6. Per-run configurability.** Settings as a function of the run context: not stated. Stated instead:
- The workspace can be passed per run: `reviewer.run_sync(..., workspace=ReadOnlyWorkspace(result.workspace))`.
- "Only what is bound to the `Agent` carries over to a delegate; capabilities, toolsets, instructions, and model settings passed to `run()` do not. So bind `Coder` with `Agent(capabilities=[...])`: passing it to `run()` raises a `UserError` unless you also pass `sub_agents=False`."
- Model-specific instruction blocks follow "the model handling each request".

**7. State.**
- Files in the workspace: "A workspace outlives the run that used it."
- Processes: "Commands outlive the agent run, so servers keep running; there is no completion notification or automatic wake-up after a final response."
- Harness files in the workspace: "Tool-output spills and Shell background-job files are under `.pydantic-ai-harness/` (git-ignored)"; "Spills in `.pydantic-ai-harness/tool-output/` are never pruned".
- Conversation: message history (`message_history=result.all_messages()` continues in the same files). "Message history can't move a `LocalWorkspace` to another directory."
- Sandbox identity: `result.workspace` (close with `await result.workspace.backend.aclose()`; "This closes the client, not necessarily the sandbox").

**8. Interactions.**
- Approvals: "`autonomy` is guidance to the model, not a limit on its tools. Nothing stops the agent from editing or running commands if it ignores the sentence. To require approval before writes or commands, add `Permissions`."
- Sub-agents: `delegate_task` to `self`, "a fresh run of the same agent `Coder` is bound to. The delegate starts without this conversation ... and it has everything the agent has -- the same model, workspace, instructions, and capabilities, including an approval gate, guardrail, or audit hook bound next to `Coder`, so those see the commands a delegate runs too. A delegate can delegate in turn, up to three levels counting the top-level run (`SubAgents.max_depth`)."
- `task_control=TaskControl()`: delegations "in the background, steered with `message_task`, answered when they ask with `ask_parent`, cancelled, and resumed".
- Durable execution: "`Coder` works under Temporal, DBOS, and Prefect: attach it next to the workspace and the durability capability". "On Temporal, `delegate_task` delegates to `self` only". Upgrade note: "This adds workspace `exists` and `stat` calls at run start, so Temporal and DBOS runs started before the upgrade no longer replay: let them finish or version the deployment first."
- Telemetry: "Each attempt emits a `repair_tool_arguments` span through `ctx.tracer`, without arguments or file contents. Other Coder operations rely on core tool spans and on the events its `FileSystem` and `Shell` capabilities emit." Shell progress events: `CommandStartedEvent`, `CommandOutputEvent`, `CommandFinishedEvent`.
- Web UI: "With a sandbox, the CLI keeps one sandbox for the session, but `to_web()` starts a new one for each message because the web protocol does not carry the workspace ref".

**9. Limits, caveats, security warnings.**
- "Don't pass `os.environ`: that hands the model's commands every secret in the process, LLM API keys included."
- Local command env: "Commands in a `LocalWorkspace` get your `PATH`, `HOME`, `LANG`, `LC_ALL` and `LC_CTYPE` ... and nothing else from your environment."
- "host files remain accessible to commands in a local workspace."
- "File writes keep the standalone filesystem's read-only path rules (`.git`, `.env`, keys, and secrets); shell can bypass these rules."
- `unrestricted_filesystem=True`: "This permits modifying secrets and repository metadata: use it only when you trust the agent and its inputs. Shell commands were already unrestricted."
- "`denied_env_patterns` does not filter `LocalWorkspace(env=)`."
- "`WindowsWorkspace`, like it, gives the agent unrestricted host access".
- "Coder does not include planning or the `run_command` family."
- Delegation cost: "A delegate explores the project again from a fresh context, so delegation the user did not ask for multiplies tool calls and cost."
- Tool-argument repair: "Repair is heuristic: malformed input can be ambiguous, and inferred strings may differ from the model's intent."
- Result bounds: 2,000 lines / 50,000 characters per `read_file`, "1,000 lines or files per search or listing", 64,000-character tool-output limit; foreground shell "waits at most 270 seconds" and returns "the last 16,000 bytes of output".
- Remote sandbox: "`Coder` names the working directory and loads repo instructions at run start, which creates the sandbox before the model's first request."
- Cleanup: "Do not create or attach a backend merely to delete a sandbox."

**10. Maturity signals.** 0.x notice (above). Long "Upgrading" section listing behaviour changes; "Removed arguments are still accepted, emit a `HarnessDeprecationWarning` naming the fix, and are ignored." On the GPT-specific `'max'` sentences: "The evidence for them is weak".

### Coder: specific questions
- **Ready-made agent, embeddable, headless?** Yes as a capability on your own `Agent`, run with `agent.run_sync(...)` / `agent.run(...)`; no terminal needed. Overview page: "A ready-made coding agent in one capability ... You supply the workspace it runs in, and any guardrails" and "build on `Coder` and never open Pax". A prebuilt agent object also exists: `pydantic_ai_harness.coder:coder_agent` ("model-less and named `coder`"). `autonomy='max'`: "Never asks ... Use it for runs nobody can answer, such as CI jobs."
- **Constructed how?** `Agent('anthropic:claude-opus-5-5', capabilities=[LocalWorkspace('.'), Coder()])`.
- **Bundles:** `FileSystem`, `Shell`, `RepoContext`, `SubAgents`, `ClearToolResults`, private `ToolOutputLimits`, `RepairToolArguments`, default instructions, prompt caching, strict mode off, `AnnounceWorkingDirectory`. Not included: planning, `run_command` family, `Permissions`.
- **Needs:** a workspace capability (local or sandbox); `rg` (and `git`) in a remote image for fast search.
- **How the result comes back:** `result.output` (printed in the examples) plus the edited files left in the workspace, reachable via `result.workspace`. A diff, patch, branch or PR as the return value: not stated. The only git-hosting mention is passing a token to commands: `LocalWorkspace('.', env={'GH_TOKEN': os.environ['GH_TOKEN']})`.
- **Remote sandbox instead of local machine?** Yes: Modal, E2B, Render, Sprites, Daytona, boxd named on this page; `DockerContainer` and `SmolSandbox` on their own pages. Example: `Agent('anthropic:claude-opus-5-5', capabilities=[ModalSandbox(), Coder()])`.
- **Approvals/permissions in headless mode:** only the `autonomy` statements above and "To require approval before writes or commands, add `Permissions`." What happens to an unanswered approval in a headless run: not stated on this page (the overview lists `Deny Unanswered`: "Deny approval and question calls that nobody answered by the end of an unattended run, in parent and child agents").

---

## 2. `harness_code-mode.md` — Code Mode

**1. What it is.** "Code Mode lets the model call your tools from one sandboxed Python program instead of a model turn per dependent batch of tool calls. `CodeMode` puts them behind a `run_code` tool: the model writes code that calls them as functions, with loops, conditionals, variables, and `asyncio.gather`, and the Monty sandbox runs it." Intermediate results stay in the sandbox; only the last expression (and prints) return to the model.

**2. Where it lives.**
- `pydantic_ai_harness.CodeMode` (module `pydantic_ai_harness.code_mode`).
- Extra: `pip install "pydantic-ai-harness[codemode]"` ("`code-mode` is an alias"). With Temporal: `"pydantic-ai-harness[codemode,temporal]"`.
- Dependency: Monty (`pydantic_monty`). Optional remote Monty server: "Run the server on `pydantic-monty>=1.7.0`". Session-storing server needed for turns-as-activities, "as Logfire Agent Sandboxes does".
- API key: none for local. Remote: "A URL connects without a key"; auth via a factory returning `pydantic_monty.AsyncMontyRemote` with `metadata=`.

**3. Key API.**
- `CodeMode(...)`, bases `AbstractCapability[AgentDepsT]`. Attributes (exact names, defaults): `tools` (`ToolSelector`, `'all'`), `max_retries` (`3`), `id` (`'code_mode'`), `max_tool_calls` (`100`), `os_access` (`None`), `mount` (`None`), `os_policy` (`None`), `external_modules` (`None`), `resource_limits` (`None` = "30-second execution and 256 MiB heap backstop"; or `'unlimited'`), `allow_final_output` (`False`), `eager` (`False`), `speculate` (`None`; names or `'declared'`), `monty_sandbox` (`None`), `monty_sandbox_url` (deprecated), `repl_store` (`None`), `dynamic_catalog` (`True`), `speculation_stats` (read-only counters).
- Tool exposed: `run_code` (argument `code`, plus `restart: true`); tool kind `'code_mode.run_code'`; call parts promoted to `RunCodeCallPart`, args `RunCodeArgs`.
- `tools` selector forms: `'all'`; `Sequence[str]`; callable `(ctx, tool_def) -> bool | Awaitable[bool]`; metadata dict, e.g. `CodeMode(tools={'code_mode': True})`.
- `CodeModeReplStore` (Protocol): `async load(ctx) -> bytes | None`, `async save(ctx, state: bytes | None) -> None`.
- From `pydantic_monty`: `MountDir(virtual_path=, host_path=, mode=)`, `OSAccess`, `NOT_HANDLED`, `ExternalModule`, `AsyncMontyRemote`.
- Other names: `FOLD_INTO_CODE_MODE` (`'fold_into_code_mode'`), `CodeModeReturnSchemaWarning`, `CodeModeToolset`.
- `from_spec(tools='all', max_retries=3, *, id='code_mode', description=None, defer_loading=False, max_tool_calls=100, resource_limits=None, eager=False, speculate=None, monty_sandbox: str | None = None, dynamic_catalog=True, allow_final_output=False, **kwargs)`.

**4. What it requires.**
- Workspace: not required. Mounts are host paths: "Mounts are directories on the machine running the agent, not the run's workspace."
- Code execution: yes, this capability is model-written code execution (in Monty). Local default is a subprocess: `monty_sandbox` runs code "on a remote worker instead of a local subprocess"; "Unset, code runs locally."
- Shell: no. `Shell`'s `run_command` and `start_command` "stay native".
- Model provider: no restriction stated. `speculate` "puts runs in streaming mode". "Eager mode needs asyncio".

**5. YAML/JSON agent spec.** Yes. "`CodeMode` works with Pydantic AI's agent spec for defining agents in YAML or JSON":
```yaml
capabilities:
  - CodeMode:
      tools: ['search', 'fetch']
      max_retries: 5
```
Loaded with `Agent.from_file('agent.yaml', custom_capability_types=[CodeMode])`: "Pass `custom_capability_types` so the spec loader can instantiate `CodeMode`." Not expressible in a spec: "`os_access`, `mount`, `repl_store`, and a `monty_sandbox` factory have no JSON schema"; spec `tools` is `Literal['all'] | Sequence[str] | dict[str, Any]` (no callable).

**6. Per-run configurability.**
- `tools` callable receives the run context: `(ctx, tool_def) -> bool | Awaitable[bool]`.
- `repl_store.load(ctx)` / `save(ctx, state)`: "Key it by `ctx.conversation_id`".
- `monty_sandbox` factory takes no arguments; it is "called for each run, or for each turn when turns run as Temporal activities".
- Host access is not per-run: "These parameters are fixed when the capability is built, so construct `CodeMode` per request to scope any granted access to that request."
- `for_run(ctx)`: "Return a fresh instance so concurrent runs don't share announcement or speculation state."

**7. State.**
- REPL: "Variables, imports, and function definitions persist between `run_code` calls in one agent run"; "Each agent run starts a fresh REPL." Under Temporal: "The REPL is process-local state for one run, not durable storage".
- Optional `repl_store` across runs (opaque Monty dump). "The store isn't used under durable execution".
- Remote server sessions (stored server-side, ID returned per turn).
- Message history: `run_code` tool return metadata `tool_calls` (`dict[str, ToolCallPart]`), `tool_returns` (`dict[str, ToolReturnPart]`), optional `speculation`.
- Instructions: tool catalog as `InstructionPart` id `toolset:code_mode:catalog`, `on_change='append'`.
- `speculation_stats` on the capability instance (process memory, "across all runs of that capability instance").

**8. Interactions.**
- Deferred tools / approvals:
  - "Framework control tools, undiscovered deferred tools, `requires_approval=True` and external tools, native fallbacks, and other code-execution tools stay native".
  - "Approval-required (`requires_approval=True`) and external (`kind='external'`) tools stay native under `tools='all'`, so their deferred calls pause the run as usual; an explicit selector can still sandbox them. A sandboxed call that needs approval or is deferred, including one from a toolset wrapped with `.approval_required()` or a tool that raises `ApprovalRequired` or `CallDeferred` from its body (both keep `kind='function'`), needs a `HandleDeferredToolCalls` (or equivalent) capability to resolve it inline; without one, it raises an error the model sees as a retry."
  - "Tools gated by `.approval_required()` keep `kind='function'` and are still sandboxed."
  - Eager: "hooks around `run_code` run only once the call is fully written, so they can't approve or change lines that already ran." Speculation: "hooks, approval, and guardrails on `run_code` can't stop a call already started."
- Tool Search: tools with `defer_loading=True` "stay out of `run_code` until discovered".
- Durable execution:
  - "Durable execution integrations can record nested calls for deterministic replay."
  - Temporal: "`run_code` still executes in workflow code and re-executes on replay." "Model requests and, by default, nested tool calls are activities". "replay rebuilds it by re-running the recorded snippets against recorded activity results."
  - "Temporal fails a workflow task that doesn't yield within 2 seconds, so move heavy computation into a tool, or run turns as activities on a remote worker".
  - "When snippets run in Temporal workflow code, `CodeMode` disables `max_duration_seconds`, even an explicit override".
  - "`mount` reads and writes, `os_access` callbacks, and host-clock calls run again on replay, and changed results can ... [cause] a `NondeterminismError`."
  - Remote turns as activities: "With a remote `monty_sandbox`, Code Mode runs each turn as its own activity." "This needs a Monty server that stores sessions". "Each turn takes and returns at most 1 MiB, half Temporal's default payload limit".
  - Host modules "run again when a Temporal workflow replays or a DBOS or Prefect workflow recovers. Keep them to reads that return the same result each time."
  - Concurrency: "Durable engines that record nested calls as steps number them as they start ... Pass `parallel_execution_mode='sequential'` to the durability capability to prevent this."
  - `eager`: "disabled under durable execution such as Temporal or DBOS". `speculate`: "disabled under durable execution such as Temporal or DBOS".
- Sub-agents: not stated on this page.
- Usage limits: "Nested calls also count toward the run's `tool_calls_limit`, along with the `run_code` call making them."
- Telemetry: "each `run_code` span fans out into spans for its nested tool calls". Host-module calls "emit no spans of their own". Eager: "Tools called from statements that ran early are traced before the `run_code` span opens." Speculation lifecycle emitted as capability events in the `code_mode` namespace (`SpeculativeCallLaunchedEvent`, etc.).

**9. Limits, caveats, security warnings.**
- "The catalog puts tool definitions, including MCP-supplied names, descriptions, and schemas, into the instructions. Tool definitions are trusted operator configuration ... connect only MCP servers you trust."
- "Monty doesn't authenticate a dump. Return only states your application saved, from storage no one else can write to."
- "Use `https://` unless the network is trusted: the connection carries your agent's tool calls and results."
- Remote auth: "Put credentials there, not in the model's instructions or tool arguments".
- "Monty doesn't guarantee heap integrity after the limit fires, even if the worker survives."
- Defaults: 30 s per snippet, 256 MiB heap, `max_suspensions` 1,000 per session, `max_tool_calls` 100 per `run_code` call, "Printed output over 10 MiB makes `run_code` return a model retry."
- Resets do not replay: "The retry lists nested calls already started, so the model can avoid repeating side effects; Code Mode doesn't replay them." "Nothing stops the model from calling those tools again."
- Eager: "Side effects from code that already ran can't be undone."
- Speculation: "Unused requests still incur API charges, consume rate limits, and send arguments to external services; cancellation doesn't undo a sent request." `'declared'` trusts `metadata={'read_only': True}` or "an MCP server's `readOnlyHint`"; "A declaration is the author's claim, not a proof".
- Python subset: "No third-party imports." Allowed stdlib list is fixed (`sys`, `typing`, `asyncio`, `math`, `json`, `re`, `datetime`, `os`, `pathlib`, `csv`, `hashlib`, ... ). "No `import *`." "`asyncio.gather(...)` takes positional awaitables but no keyword arguments."
- Tool naming: "A sandboxed tool can't be named after a Python builtin such as `list`, `open`, or `print` ... `CodeMode` raises `UserError`. Rename the tool, or prefix a toolset whose names you don't control with `toolset.prefixed(...)`."
- Return schemas: "A tool without a return schema is callable, but its signature shows `-> Any`, so the model must guess the result's shape"; fix with "a return annotation or an MCP `outputSchema`".
- Data shapes: "`Decimal`, `UUID`, and `datetime` arrive as strings, and mapping keys are stringified".
- Overlay mounts: default `mode='overlay'` writes "do **not** reach the host".
- IPython variant: "IPython Code Mode runs model-written code with the permissions of the user running the agent. Do not run it in a webserver, or anywhere it handles untrusted input, without a sandbox around the agent."

**10. Maturity signals.** 0.x notice. Several deprecated names still accepted with warnings (`max_duration_secs`, `monty_sandbox_url`, positional `os_access` callback "works until the next breaking release", `closed_statements`, `sandbox_function`). "`dynamic_catalog=False`, the default in earlier releases". "Servers before 1.5 speak WebSockets, which this client no longer uses." Positioning table: Code Mode "Built for: Production and web-facing agents".

### Code Mode: specific questions
- **What executes the code?** Monty: "Code runs inside Monty, a sandboxed Python subset". Locally in a subprocess, or on a remote Monty server set by `monty_sandbox` ("Each worker is a gRPC stream"). "Only code execution moves to the worker. Tools, `os_access`, and `print` output stay in your process".
- **What can the code reach?** The selected tools (as `async def` functions), allowed stdlib modules, and nothing of the host by default: "Sandboxed code starts with no access to the host's files, environment, or clock; `mount`, `os_access`, and `os_policy` add controlled access." Comparison table, row "Filesystem and network": "Only through `mount`, `os_access`, and tools". `external_modules` functions run "on the host, outside the sandbox". With `allow_final_output=True` it can also submit the run's final output.
- **Safety/isolation statements:** table row "Safe in a webserver: Yes"; "Use Code Mode for anything web-facing"; "By default, sandboxed code cannot touch the host -- no filesystem, environment variables, or clock." Caveat: "The built-in `OSAccess` has an isolated filesystem and environment but uses the host clock by default; custom OS handlers can expose other host resources." "Pass `resource_limits='unlimited'` only when another execution boundary supplies equivalent limits".
- **Durable execution / replay:** see field 8. Key sentences: "`run_code` still executes in workflow code and re-executes on replay"; "Keep workflow-side code deterministic"; "Put external reads, writes, clock access, and other side effects in wrapped tools so Temporal records them as activities; replay may not flag changed arguments to an activity at the same history position, so replay validation is no substitute"; with a session-storing remote server "replay reads each turn's result from history instead of connecting to the server"; a turn retry "reruns the turn from the same state; writes the turn made to a `'read-write'` mount aren't undone, so it makes them again". DBOS/Prefect: host module functions "run again when ... a DBOS or Prefect workflow recovers"; side effects belong in a tool "decorated with `@DBOS.step`" and "make it idempotent, since a recorded call can still run again if it fails before its result is saved."

---

## 3. `harness_researcher.md` — Researcher

**1. What it is.** "`Researcher` gives a Pydantic AI agent a compact stack for broad web research with source-backed answers. It is a regular combined capability made from the capabilities below, so you can use it as-is or take it apart."

**2. Where it lives.** `pydantic_ai_harness.Researcher` (source dir `pydantic_ai_harness/researcher/`). Extra: `pip install "pydantic-ai-harness[researcher]"` ("the local search and fetch fallbacks (DuckDuckGo search, page-to-Markdown fetching)"). External: the model provider's native web search/fetch where supported, else DuckDuckGo. Search API key: not stated.

**3. Key API.** `Researcher(instructions=DEFAULT_RESEARCHER_INSTRUCTIONS, subagents=None, store=None)`, bases `CombinedCapability[AgentDepsT]`.
- `instructions`: "Replaces `DEFAULT_RESEARCHER_INSTRUCTIONS`; `None` adds no instructions."
- `subagents` (`Sequence[SubAgent] | None`): "`None` uses a focused web `researcher` delegate; an empty sequence leaves delegation out."
- `store` (`OverflowStore | WorkspaceOverflowStore | None`): "`None` uses the run's workspace."
- `researcher_agent`: "Model-less research agent for CLIs that load `module:variable` targets." (`Agent[object](name='researcher', capabilities=_capabilities)`).
- Contents, in order: default instructions; core `WebSearch(local=True)`; core `WebFetch(local=True)`; `SubAgents` (default sub-agent `researcher`); `ToolOutputLimits`.

**4. What it requires.** A workspace, only for tool-output spills: "Oversized tool results are stored in the run's workspace, under `.pydantic-ai-harness/tool-output/` (git-ignored), so a run without one fails at its start." Workaround: "To run without a workspace, pass `Researcher(store=LocalFileOverflowStore())`; spills then stay on the machine running the agent". Shell / sandbox / code execution: none stated. Model provider: any; native search "when the model supports it, with a local DuckDuckGo fallback when it doesn't".

**5. YAML/JSON agent spec.** not stated.

**6. Per-run configurability.** not stated.

**7. State.** Spill files in the workspace (or the overflow store); otherwise message history. No other store stated.

**8. Interactions.**
- Deferred tools / approvals: not stated.
- Durable execution: "It works under durable execution too: pass `Researcher()` next to `TemporalDurability()`, `DBOSDurability()`, or `PrefectDurability()` when you construct the agent, and keep the workspace attached for its tool-result spills."
- Sub-agents: `SubAgents(agents=[sub_researcher], agent_folders=None)`; "Pass `subagents=[]` to disable delegation, or supply your own `SubAgent` entries." "A custom delegate needs its own store configured."
- Telemetry: not stated.

**9. Limits, caveats, security warnings.** "a run without one fails at its start" (workspace). No security warnings on the page.

**10. Maturity signals.** 0.x notice only.

---

## 4. `harness_integrations.md` — Integrations (index page)

**1. What it is.** "Each integration is a Pydantic AI Harness capability that gives an agent the tools of one outside service. Most connect to the service's own hosted MCP server, and the credential you pass decides what the agent can reach."

**2. Where it lives.** `pydantic_ai_harness` (per-integration pages linked). Extras, binaries, API keys per integration: not stated on this page (only "the credential you pass decides what the agent can reach").

**3. Key API.** Class names and constructor arguments: not stated. Listed integrations:
- Code and engineering: GitHub, Linear, Macroscope ("run a local Macroscope code review"), LocalStack ("emulated AWS environment").
- Documents, mail, and chat: Google Workspace, Notion, Slack ("read and send Slack messages, browse channels, and work with canvases").
- Customers, sales, and meetings: Day AI, Grain, Pylon, StackOne.
- Analytics and telemetry: Pixeltable, PostHog, Logfire MCP.
- Social media: Ordinal.
- Gitea, Redmine, BookStack, Mattermost: not listed.
- "A service not listed here": "If the service runs an MCP server, connect it with the core MCP capability. For tools from other libraries, see Third-Party Tools."

**4. Requires.** not stated (per integration).
**5. Spec.** not stated.
**6. Per-run configurability.** not stated.
**7. State.** not stated.
**8. Interactions.** not stated.
**9. Limits/caveats.** not stated.
**10. Maturity.** No 0.x notice on this page; nothing else stated.

---

## 5. `harness_docker-container.md` — Docker Container

**1. What it is.** "Run your agent's commands and file edits in a local Docker or Podman container, created on first use, away from your machine's files and processes." "This capability supplies execution only. Compose it with tools or capabilities that use the workspace, such as `Coder`, `Shell`, or `FileSystem`."

**2. Where it lives.** `pydantic_ai_harness.docker_container` (`DockerContainer`, `DockerContainerBackend`, `DESKTOP_DOCKERFILE`); also `from pydantic_ai_harness import DockerContainer`. Extra: none: "The capability runs the `docker` CLI already on your machine, so it needs no extra of its own." Binary: `docker` (or `podman`) CLI on `PATH`. API key: none.

**3. Key API.**
- `DockerContainer(image=None, working_dir='/workspace', env=None, allow_internet_access=True, docker_args=(), executable='docker', authority='operator', path_authority=None, desktop=False)`, bases `AbstractCapability[AgentDepsT]`.
- Methods: `backend(ref: WorkspaceRef) -> DockerContainerBackend`, `async destroy(ref: WorkspaceRef) -> None`, `get_workspace(ctx: RunContext[AgentDepsT], *, ref: WorkspaceRef | None) -> WorkspaceBackend | None`.
- `DockerContainerBackend(image=None, ref=None, working_dir='/workspace', env=None, allow_internet_access=True, docker_args=(), executable='docker', desktop=False)`, bases `WorkspaceBackend`, `SupportsCommands`, `SupportsDisplay`.
- `WorkspaceRef(provider='docker', id=<container name>)`; `result.workspace.ref`; run arguments `workspace=ref`, `workspace=backend`, `workspace='new'`.
- "`DockerContainer()` without an `image` only attaches to and removes containers by ref."

**4. What it requires.** It is a workspace/sandbox provider (shell + file system inside a container). Host: "The machine running the agent must be Linux or macOS ... on Windows, a run raises `NotImplementedError`." Image "needs a POSIX `sh` and the usual file utilities". Model provider: none specific.

**5. YAML/JSON agent spec.** Implied yes, only in the rename section: "To load specs saved before the rename, pass the deprecated `DockerSandbox` class in `custom_capability_types`. To migrate a spec, rename its `DockerSandbox` block to `DockerContainer`. The options are unchanged." No spec example on the page.

**6. Per-run configurability.** Settings as a function of the run context: not stated. `get_workspace(ctx, *, ref)` receives the run context. Per-run selection of the container via `workspace=` on the run; "`DockerContainer`'s settings don't apply to a backend you pass as `workspace=`. Give the backend its own."

**7. State.** The container itself: "It keeps running after the run. Nothing removes it, and there is no idle or lifetime limit." Identity: `WorkspaceRef` ("holding the container's name"), carried in message history ("Pass the message history, and the next run works in the same container, starting it if stopped") or stored by the application. Label `ai.pydantic.workspace=true`.

**8. Interactions.**
- Deferred tools / approvals: not stated.
- Durable execution: only for the desktop image build: "under durable execution, do this before the first run, so the build doesn't count against a step's timeout".
- Sub-agents: not stated.
- Telemetry: "`DockerContainer` emits no spans of its own. Core's instrumentation records `pydantic_ai.workspace.provider` (`docker`) and `pydantic_ai.workspace.id` (the container's name) on the agent run span, and each command or file operation runs inside its tool call's span."
- With `Coder`: "`Coder` creates it when the run starts, to load the repository's instructions, even if no tool is called. Pass `Coder(repo_context=False)` to wait for the first tool call."

**9. Limits, caveats, security warnings.**
- "A container shares your machine's kernel, so it is a weaker boundary than a VM".
- "Commands run as the image's user, usually `root`".
- Network default on: "It reaches the internet, your local network and services on this machine through Docker's default bridge. Pass `allow_internet_access=False` to run it with `--network none`."
- "Don't mount the Docker socket or directories holding secrets."
- "Whoever passes a ref runs commands in that container, so only pass refs your application stored itself." "Anyone who can run `docker` can add that label, though."
- "While a command runs, its `env` values are visible in process listings (`ps`) on your machine."
- "Docker adds the proxy settings in your `~/.docker/config.json` to every new container as environment variables."
- "`image` is pulled by tag; pin a digest".
- `env`: "The agent's commands can read these, so leave out secrets it shouldn't see."
- "A new container gets `--pids-limit 2048`".
- "The image's entrypoint doesn't run".
- "Creating or starting the container, including pulling the image, isn't bounded by a command's `timeout`."
- "File operations run as commands in the container, so large files are slow."
- Lost containers after a crash: find with `docker ps --all --filter label=ai.pydantic.workspace=true`. "A failed run returns no result, so remove its container in an `on_run_error` hook".
- Remote daemon: `export DOCKER_HOST=ssh://dev@build-box`; "Paths in `docker_args` ... are paths on that host".
- Desktop image "doesn't get security updates".

**10. Maturity signals.** 0.x notice. Renamed: "This capability was `DockerSandbox` ... The old names still import from there, with a `HarnessDeprecationWarning`, until a future release removes them." "the `DockerSandbox` name is kept for a possible capability built on Docker Sandboxes, Docker's microVM product."

---

## 6. `harness_smol-sandbox.md` — Smol Sandbox

**1. What it is.** "Run your agent's commands and file edits in a smolvm microVM on your own machine, isolated from your files and processes, without a cloud account." "This capability supplies execution only."

**2. Where it lives.** `pydantic_ai_harness.smol_sandbox` (`SmolSandbox`, `SmolSandboxBackend`). Extra: `smol` (`pip install "pydantic-ai-harness[coder,smol,anthropic]"`); "The `smol` extra installs smolmachines, which runs VMs on this machine." Host requirement, one of: "macOS on Apple silicon" or "Linux on x86_64 or aarch64 with glibc 2.34 or newer. The user running the agent needs read and write access to `/dev/kvm`." No Windows ("smolmachines has no Windows build"). Cloud account / API key: none.

**3. Key API.**
- `SmolSandbox(image=None, cpus=None, memory_mb=None, allow_internet_access=False, working_dir='/workspace', env=None, desktop=False, authority='operator', path_authority=None)`, bases `AbstractCapability[AgentDepsT]`. Methods `backend(ref)`, `async destroy(ref)`, `get_workspace(ctx, *, ref)`.
- `SmolSandboxBackend(sandbox=None, ref=None, image=None, cpus=None, memory_mb=None, allow_internet_access=False, working_dir='/workspace', env=None, desktop=False)`, bases `WorkspaceBackend`, `SupportsCommands`, `SupportsDisplay`; `async get_sandbox() -> smol.AsyncMachine`; `async run(command, *, shell=False, env=None, timeout=None) -> CommandResult`.
- `WorkspaceRef(provider='smol', id='<id>')`; VM names "`pydantic-ai-` and 32 hex digits".

**4. What it requires.** It is a workspace/sandbox provider. Needs hardware virtualisation on the agent's host (`/dev/kvm` on Linux). "The smol SDK needs asyncio. Under Trio, operations raise `UserError`." Model provider: none specific.

**5. YAML/JSON agent spec.** not stated.

**6. Per-run configurability.** Settings as a function of the run context: not stated. `get_workspace(ctx, *, ref)` receives the run context; VM chosen per run via `workspace=`; "`SmolSandbox`'s settings don't apply to a backend you pass as `workspace=`."

**7. State.** VM disk on the host: "Its disk stays on this machine after the run. The VM shuts down when your process exits, but nothing deletes it." "smolmachines saves a VM's disk when the VM stops or when `sync` runs inside it, so stop the VM before your process exits, or its recent file changes can be lost". Identity via `WorkspaceRef` in message history or application storage.

**8. Interactions.**
- Deferred tools / approvals: not stated.
- Durable execution: "Durable execution rebuilds the workspace from its ref, so it only works with VMs `SmolSandbox` booted."
- Sub-agents: not stated.
- Telemetry: "`SmolSandbox` emits no spans of its own. Core's instrumentation records `pydantic_ai.workspace.provider` (`smol`) and `pydantic_ai.workspace.id` on the agent run span". "Treat the recorded id like a ref: any process of your OS user on this machine can attach to the VM with it."

**9. Limits, caveats, security warnings.**
- "The VM is the boundary. It has its own kernel and filesystem. Nothing from this machine is mounted into it, no ports are published, and none of your environment variables reach it."
- Network off by default; with `allow_internet_access=True`: "That access is unrestricted and comes from this machine, so the VM can reach anything this machine can, such as your local network or a cloud metadata endpoint."
- "smolvm runs in your process with your OS user's permissions. `SMOLVM_*` environment variables configure it, and some, like `SMOLVM_SECCOMP=off`, turn off its own confinement on Linux. Don't let untrusted input set them."
- "`cpus` and `memory_mb` cap one VM. Nothing limits how many VMs a process boots."
- "Only pass refs your application stored itself, and don't build `SmolSandboxBackend(ref=...)` from user input." "The name doesn't prove origin".
- "Files move 64 KiB per command, so a file of several MiB takes seconds to read or write."
- "A command whose output passes 10 MiB is stopped with `WorkspaceOutputLimitError`."
- Default image: "smolvm's own Alpine Linux, which has BusyBox but no Python, git or ripgrep."
- "On an unsupported platform, importing `pydantic_ai_harness.smol_sandbox` raises `ImportError`."
- Lost VM after crash: found only via logs ("search your logs for `Creating smol VM <id>`").

**10. Maturity signals.** 0.x notice only.

---

## 7. `harness_background-tools.md` — Background Tools

**1. What it is.** "`BackgroundTools` lets selected tools run in the background while the agent continues without waiting." The model gets a "started" message with a task ID, and "When the tool finishes, the model receives the result with the same task ID" as a follow-up message.

**2. Where it lives.** `pydantic_ai_harness.BackgroundTools` (module `pydantic_ai_harness.background_tools`). Extra: none of its own (`pip install "pydantic-ai-slim[openai]" pydantic-ai-harness`). For specs: `pip install "pydantic-ai-slim[spec]" pydantic-ai-harness`. No external service.

**3. Key API.** `BackgroundTools(tools: ToolSelector = {'background': True})`. Selector forms: metadata (`BackgroundTools(tools={'kind': 'research'})`), names (`tools=['slow_research', 'deep_dig']`), function (`tools=lambda ctx, td: td.name.startswith('research_')`). Tool-side: `metadata={'background': True}` or `metadata={'background': 'optional'}` (model sees a `run_in_background` argument). Follow-up type: `BackgroundToolResultPart` (a `CapabilityPart`; fields `tool_name`, `tool_call_id`, `outcome`). Bulk marking: `SetToolMetadata` or `FunctionToolset.with_metadata(background=True)`.

**4. What it requires.** No workspace, shell, sandbox or code execution. Model provider: none specific.

**5. YAML/JSON agent spec.** Yes:
```yaml
capabilities:
  - BackgroundTools: {}
```
`Agent.from_file('agent.yaml', custom_capability_types=[BackgroundTools])`. Spec arguments: not shown.

**6. Per-run configurability.** `tools` selector may be a function of `(ctx, td)`. Model can decide per call with `'optional'`.

**7. State.** Running tasks in process (asyncio tasks / sync threads); results enqueued as `BackgroundToolResultPart` into message history ("stay in server-side history"). "A run waits for its background tools to finish". No external store.

**8. Interactions.**
- Deferred tools / approvals: "A run waits for its background tools to finish, also when it pauses for deferred tools." "At a deferred-tool pause, the results are added to the message history after the paused step, in the order the calls were made, so a resumed run sees them, even after a restart." "Because the pause waits, `DeferredToolRequests` reaches the caller only after the slowest background tool finishes. To answer approvals while background tools keep running, resolve them inside the run with a `HandleDeferredToolCalls` handler." "`ModelRetry`, `ToolFailed`, approval, and deferral errors are reported to the model as text".
- Durable execution: "`BackgroundTools` works with Temporal." "With DBOS, put durable work in an explicit DBOS step and call that step from the background tool." "Do not call `ctx.enqueue()` inside a durable activity or task. Its messages cannot be restored during replay."
- Code Mode: "Sequential tools, realtime sessions, and calls that code mode's `run_code` makes from its sandbox run normally, even with `run_in_background`."
- Sub-agents: not stated.
- Telemetry: "`BackgroundTools` does not add tracing spans. Pydantic AI's tool span ends when the started message is returned, so it does not cover the tool's work or record a failure."
- Hooks: "`wrap_tool_execute` hooks of capabilities listed before it, and tool result events, see the started message."
- UI adapters: "The Vercel AI and AG-UI message conversions leave capability parts out".

**9. Limits, caveats, security warnings.**
- "`run_stream()` and `run_stream_sync()` wait for background tools but do not deliver their results."
- "Results left queued aren't delivered. ... With `run()`, `run_sync()`, `run_stream()` or a UI adapter, they're dropped." (in the two listed cases).
- "Python cannot stop a synchronous tool before it returns. Cancelling the run will still wait for that tool."
- "A synchronous background tool may change shared data at the same time as the agent or another tool."
- "The result reaches the model as a user message, in plain text that names the tool and task. A tool that returns untrusted content, such as a fetched web page, can make that content look like another task's result. Delimit or sanitize such output inside the tool."
- "`ToolReturn.metadata` is discarded."
- "A pending call counts toward `tool_calls_limit`."
- "List `RepairToolArguments`, or `Coder`, which includes it, before `BackgroundTools`."
- "Any other tool exception ends the run with the original exception".

**10. Maturity signals.** 0.x notice only.

---

## 8. `harness_dynamic-workflow.md` — Dynamic Workflow

**1. What it is.** "`DynamicWorkflow` gives the orchestrator one tool, `run_workflow`. The model writes a Python script that runs in the Monty sandbox, with each named sub-agent available as an async function. Like Code Mode, it replaces repeated tool calls with code; unlike Code Mode, it calls whole agents rather than individual tools."

**2. Where it lives.** `pydantic_ai_harness.DynamicWorkflow` (module `pydantic_ai_harness.dynamic_workflow`). Extra: `pip install "pydantic-ai-harness[dynamic-workflow]"` ("The script runs inside the Monty sandbox, so install the extra"). No external service or key.

**3. Key API.**
```python
DynamicWorkflow(  # all parameters are keyword-only
    agents=[...],  # Sequence[AbstractAgent | WorkflowAgent], required
    tool_name='run_workflow', max_agent_calls=50, max_retries=3,
    forward_usage=True, inherit_model=False, sub_agent_usage_limits=None,
    resource_limits=None, call_scheduler=None, id=None, description=None, defer_loading=False,
)
workflow.reveal(agent)
WorkflowAgent(agent, name=None, description=None)
```
Also exported: `DynamicWorkflowToolset`, `WorkflowCall`, `WorkflowCallScheduler`, `WorkflowResourceLimits`. Announcement part: `AgentRevealPart`. Sub-agent call form in the script: `await reviewer(task='...')` ("keyword-only `task`").

**4. What it requires.** Model-written code execution in Monty (no workspace, no shell): "There is no filesystem or environment access." Sub-agents must be `Agent` objects with a `name` that is "a valid Python identifier" and a `description`. Model provider: none specific.

**5. YAML/JSON agent spec.** not stated.

**6. Per-run configurability.**
- `call_scheduler`: "It is called with the run context once per `run_workflow` call, and returns a `WorkflowCallScheduler`."
- `inherit_model=True`: sub-agents follow the parent run's resolved model ("when the host passes a per-run model override to the parent agent").
- Catalog: "The catalog is fixed when a run starts"; `reveal()` adds agents mid-run ("append-only").
- Agents list as a function of run context: not stated.

**7. State.** Script state inside the Monty sandbox for one `run_workflow` call. `max_agent_calls`: "one budget shared across every `run_workflow` call in that run". "Each call is an isolated `Agent.run` with its own model loop, history, tools, and output ... calls do not remember earlier runs." Persistent store: none stated.

**8. Interactions.**
- Deferred tools / approvals: "Sub-agent runs cannot pause for tool approval or a pending model response. The catalog omits `DeferredToolRequests` and `PendingModelResponse`; a sub-agent run that ends with either raises `RuntimeError` in the script."
- Durable execution (Temporal): "Attach `TemporalDurability` to the orchestrating agent alongside `DynamicWorkflow`, and to each sub-agent whose model requests should run as activities, then register every agent with its own `AgentPlugin`. The script runs in workflow code ... and is re-executed during replay against the recorded sub-agent results. Unlike Code Mode, a `max_duration_seconds` you set still applies inside the workflow, so a script that runs close to it can stop at a different point on replay and cause a `NondeterminismError`."
- DBOS: "When any sub-agent in the catalog carries it, every sub-agent call the script makes, and every `asyncio.sleep` it gathers, runs one at a time inside a DBOS workflow". "A sub-agent that carries `DBOSDurability` keeps checkpoints for its model requests, MCP tool calls, and tools decorated with `@DBOS.step`". "A sub-agent without `DBOSDurability` keeps no checkpoints for its model requests, so recovery runs those again."
- AWS Lambda: calls "run as the branches of one Lambda `parallel` operation". "Under other engines, sub-agents run concurrently."
- Sub-agents / `SubAgents`: "Use `SubAgents` for occasional delegations or when the parent needs to judge each result before continuing. Use `DynamicWorkflow` for scripted fan-out, chaining, voting, or retries." "Start with `SubAgents` if you are unsure." "A sub-agent cannot start its own workflow".
- Telemetry: "Each sub-agent run appears nested under the `run_workflow` span, and the span carries the exact `code` argument the model wrote". "To watch sub-agent runs inside the one tool call, set `event_stream_handler` on each sub-agent `Agent`."

**9. Limits, caveats, security warnings.**
- "A sub-agent is non-deterministic, costs tokens, and can fan out into more sub-agents."
- `forward_usage=True`: "Under concurrent fan-out it is best-effort: several sub-agents can pass the check before any of them adds to the count." "This [`max_agent_calls`] is the only knob that bounds the number of runs exactly."
- Sandbox defaults: "256 MB with no time limit"; "There is no default duration cap. A CPU-bound loop that never awaits is not stopped by sub-agent budgets and blocks the workflow thread under Temporal."
- "An uncaught error aborts the whole script"; sub-agent failure "surfaces as `RuntimeError`".
- "No third-party libraries." "No clock or randomness". `asyncio.gather` takes no keyword arguments, "including `return_exceptions=True`".
- Structured outputs arrive as `dict` (`result['value']  # not result.value`).

**10. Maturity signals.** 0.x notice. `max_duration_secs` deprecated name.

---

## 9. `harness_planning.md` — Planning

**1. What it is.** "`Planning` gives the model a structured task list it maintains through a small toolset. The plan reaches the model in the tools' results rather than the system prompt, so editing it doesn't change the cached prompt prefix. Optionally persist it, break steps into subtasks with dependencies, and react to changes through events."

**2. Where it lives.** `pydantic_ai_harness.Planning` (module `pydantic_ai_harness.planning`). Extra: none stated; stores use "a caller-owned asyncpg pool" / "a caller-owned `redis.asyncio` client", "so the harness needs no database driver". No external service required by default.

**3. Key API.**
```python
Planning(guidance=None, store=None, enable_subtasks=False, inject=True, tools=None, descriptions=None)
```
plus attributes `store_resolver` (`Callable[[RunContext[AgentDepsT]], PlanStore] | None`) and deprecated `cache_ttl`; default `id='planning'`.
- Tools: `write_plan(items)`, `read_plan()`, `add_task(content, active_form)`, `update_task_status(task_id, status)`, `update_task_statuses(updates)`, `remove_task(task_id)`; with `enable_subtasks=True`: `add_subtask(parent_id, content, active_form)`, `set_dependency(task_id, depends_on_id)`, `get_available_tasks()`.
- Statuses: `pending`, `in_progress`, `completed`, `cancelled` (+ `blocked` with subtasks).
- Stores: `InMemoryPlanStore`, `SqlitePlanStore('plan.db', session='user-123')`, `PostgresPlanStore`, `RedisPlanStore`; any `PlanStore` implementation.
- Events: `PlanCreatedEvent`, `PlanUpdatedEvent`, `PlanStatusChangedEvent`, `PlanCompletedEvent`, `PlanDeletedEvent`; subscribe with `@agent.on_event(PlanCompletedEvent)`.
- History part: `PlanReminderPart`; tag `<plan_reminder>`.

**4. What it requires.** No workspace, shell, sandbox or code execution. "`SqlitePlanStore` keeps its database on the machine running the agent, not in the workspace." Model provider: none specific; caching must be configured on the model ("`Planning` doesn't place a cache breakpoint of its own").

**5. YAML/JSON agent spec.** Yes. "`Planning` works with Pydantic AI's agent spec":
```yaml
capabilities:
  - Planning: {}
```
`Agent.from_file('agent.yaml', custom_capability_types=[Planning])`. `from_spec(*, backend: Literal['memory', 'sqlite'] = 'memory', database='.agent-plan.db', session='default', enable_subtasks=False, inject=True, guidance=None, cache_ttl=None, tools=None, id='planning', description=None, defer_loading=False)`. Postgres/Redis stores and `store_resolver` are not in the `from_spec` signature.

**6. Per-run configurability.** Yes for the store: "`store_resolver` selects one per run"; "Optional per-run store resolver, e.g. `lambda ctx: ctx.deps.plan_store`." `for_run(ctx)`: "Return a clone with this run's store resolved and cached (per-run isolation)." Other settings as a function of run context: not stated.

**7. State.** The plan, in a `PlanStore`: "By default the plan is a fresh, isolated in-memory plan per run. Pass a `store` to persist it". Also in message history: tool results with `metadata={'origin': 'pydantic-ai-harness.planning.plan_reminder.v1', 'plan': ...}` and `PlanReminderPart` records. "`PostgresPlanStore` creates its table on first use unless it exists, so only that first call needs `CREATE` on the schema."

**8. Interactions.**
- Deferred tools / approvals: not stated.
- Durable execution: "With a durable-execution capability attached, every plan store call is a journaled capability operation ... Replay reuses the recorded result instead of calling the store again, so recovering a run doesn't append a step to a persistent store a second time." "`Planning` carries the stable default `id='planning'`, so durable recovery works without configuration." "Engines that run tools and capability operations in a separate worker, like Temporal, don't carry the run's in-memory plan there: each call resolves its store from the run context. Pass a persistent `store` or a `store_resolver`". Under DBOS "a plan tool call runs alone, without overlapping other tool calls".
- Sub-agents / multi-agent: "A shared store is the whole handoff mechanism between two runs. One agent writes the plan, a second one executes it".
- Compaction: plan re-recorded "after compaction took the plan tools' results ... or cleared them (`ClearToolResults`)".
- Telemetry: not stated (typed plan events only).
- UI adapters: "history that goes through the client may lose the metadata that marks a plan tool's result (AG-UI drops it) ... Keep history on the server when that matters."

**9. Limits, caveats, security warnings.**
- "`Planning` reads the store before every model request, so a store that raises fails the run rather than degrading -- the reminder is not best-effort."
- "The planner's read-only discipline is a property of how you configure that agent ..., not something the capability enforces."
- "The plan is model-written text, so it stays on the tool result channel, never in system voice, and tags in the step text are escaped so they can't close the frame or speak as the system."
- "Direct application mutations on a `PlanStore` have no run context and do not produce run events."
- `SqlitePlanStore` "requires a file-backed database; use `InMemoryPlanStore` for ephemeral plans rather than `':memory:'`."
- "The tag was `<plan-reminder>` in earlier releases; update any prompt or parser that names the old spelling."

**10. Maturity signals.** 0.x notice. Deprecated: `cache_ttl` ("has no effect; setting it warns"), `previous_state`, "`PlanEventEmitter`, `EventCallback`, and store `event_emitter` parameters remain supported but are deprecated." Supersedes community package `pydantic-ai-todo` (Vstorm).

---

## 10. `harness_goal.md` — Goal

**1. What it is.** "Keep an unattended agent working until a caller-defined completion check accepts its final answer. Use `Goal` when nobody is available to answer follow-up questions and a successful run must satisfy a concrete condition." Mechanism: on rejection it "raises `ModelRetry` through the public output hook"; "There is no second agent loop or persisted goal object."

**2. Where it lives.** `pydantic_ai_harness.Goal` (source `pydantic_ai_harness/goal/`). Extra: not stated. External service: none.

**3. Key API.** `Goal(goal: str, verify: GoalVerifier | None = None, headless: bool = True, id: str | None = 'goal')`, bases `AbstractCapability[AgentDepsT]`. `GoalVerifier` protocol: `async __call__(ctx: RunContext[AgentDepsT], output: object, /) -> str | None` ("Return `None` when complete, or a nonempty explanation of what remains."). Bounded by `Agent(retries={'output': n})`.

**4. What it requires.** No workspace, shell, sandbox or code execution. A Python `verify` callable to enforce anything ("Without `verify`, `Goal` only adds the goal instructions and never vetoes an answer."). Model provider: none specific.

**5. YAML/JSON agent spec.** Partly, at most: "Callable verifiers are not serializable in agent specifications." `get_serialization_name(cls) -> str | None`: "Callable verifiers cannot be serialized as agent specifications." Whether a `Goal` without `verify` loads from a spec: not stated explicitly; no spec example.

**6. Per-run configurability.** The verifier receives the run context: it "can inspect dependencies and message history through `RunContext`" (example checks `ctx.deps`). `goal` text as a function of run context: not stated. "A capability instance keeps no per-run retry counter and can be reused across runs."

**7. State.** None of its own: "There is no second agent loop or persisted goal object." Rejections consume the agent's output retry budget; conversation preserved in message history.

**8. Interactions.**
- Deferred tools / approvals: "The instructions ask the model to make reasonable decisions, but do not authorize bypassing approvals or inventing credentials." "Deferred tool approvals are not completed answers and remain the host's responsibility."
- Durable execution: "Inside a durable workflow or flow (Temporal, DBOS, Prefect) the verifier is a durable operation, checkpointed as `<agent>__capability__<id>.verify`. A replay reuses the recorded result instead of calling the verifier again". "Under Temporal the verifier's `RunContext` also carries only its serialized fields, without `messages` or `prompt`; pass evidence through `deps` instead." "Under Temporal a verifier exception fails the activity, which is retried under its retry policy (unbounded by default) rather than propagating."
- Sub-agents: a judge agent can be called inside `verify` (`await judge.run(prompt, usage=ctx.usage)`).
- Telemetry: "Each completion check emits a `goal.verify` span through `ctx.tracer`. `goal.met` records whether the check accepted. `goal.description` and, for a rejection, `goal.gap` are recorded only when `trace_include_content` is enabled."
- Related capabilities named: `WrapUpAtLimits`, `RefineOutput`, `RequireVerification`, `OutputGuardrail`, Trajectory Judge.

**9. Limits, caveats, security warnings.**
- "`Goal` does not roll back tool calls or output-function side effects." "perform irreversible commits only after `agent.run()` returns an accepted result."
- "A model declaring success is not proof that files were written, tests passed, or an external operation completed."
- "Exhaustion raises `UnexpectedModelBehavior` rather than returning an unverified answer."
- "`UsageLimits` remain authoritative."
- "Partial streamed outputs are not checked. Core does not support output retries through `run_stream()`; a rejected final streamed output raises `UnexpectedModelBehavior`, and the caller may already have received partial content."
- Judge: "tells the judge to treat the answer as data, since a model-written answer could otherwise try to steer its own judge"; "its verdict can vary between calls".
- "Mode is explicit; `Goal` does not infer it from the terminal or interface."

**10. Maturity signals.** 0.x notice only.

---

## 11. `harness_examples.md` — Harness Examples

**1. What it is.** "The `examples/` directory contains complete agents to read, run, and copy into your own code." Two examples: `coding_agent.py` ("A coding agent for the current repo: `Coder` in a local workspace") and `research_agent.py` ("A web-research agent that cites every claim, built from the blocks that make up `Researcher`").

**2. Where it lives.** `src/pydantic_ai_harness/examples` in the `pydantic/pydantic-ai` GitHub repo. Run: `make install` then `uv run src/pydantic_ai_harness/examples/coding_agent.py`. Needs the provider API key from the environment "(e.g. `ANTHROPIC_API_KEY`)"; "Set `PYDANTIC_AI_MODEL=provider:model` to run it against a different model".

**3. Key API.** "Every example exposes a `build_agent()` factory you can import and embed in your own code, and a `main()` that starts an interactive session."

**4. Requires.** `coding_agent.py`: local workspace. Otherwise not stated.
**5. Spec.** not stated.
**6. Per-run configurability.** not stated.
**7. State.** not stated.
**8. Interactions.** not stated.
**9. Limits/caveats.** not stated.
**10. Maturity.** No 0.x notice on this page. "`Coder` needs none at all: Pax runs it with no setup" (`uvx pydantic-ai-pax`).

---

## 12. `harness.md` — Harness overview

### Definition and layers
- "**Pydantic AI Harness** is the official capability and harness library for Pydantic AI."
- "Everything here is one primitive: a capability, a self-contained unit of agent behavior you add to `capabilities=[...]` on any agent. There are 100+ of them, and complete agents like Coder and Researcher are themselves combinations of capabilities."
- Four layers:
  - Pydantic AI (`pydantic-ai`): "The agent framework: the agent loop, models from every major provider, tools, structured output, and the capability system". Start here when "You are building an agent, or an LLM feature in your own application".
  - Pydantic AI Harness (`pydantic-ai-harness`): "The SDK you build a harness of your own from: workspaces, file and shell tools, memory, sub-agents, context management, and ready-made agents like `Coder`". Start here when "Your agent needs to edit files, run commands, remember, delegate, or keep working through long runs".
  - `Coder`: "A ready-made coding agent in one capability ... You supply the workspace it runs in, and any guardrails". Start here when "You want a coding agent in your own code, to run, extend or swap parts of".
  - Pax (`pydantic-ai-pax`): "The TUI in front of `Coder`, and a terminal interface for any Pydantic AI agent". Headless: "as a TUI or headless with `pax -p \"...\"`".
- "Each package installs the one it is built on: `pydantic-ai-harness` installs `pydantic-ai-slim`, and `pydantic-ai-pax` installs `pydantic-ai-harness`."
- "Neither is `clai`, the legacy CLI that ships with Pydantic AI."

### Install instructions and extras
- `pip install pydantic-ai-harness` / `uv add pydantic-ai-harness`.
- "This installs `pydantic-ai-slim` with it, so it works on its own; you don't need to install Pydantic AI separately. Model providers and the CLI come via extras that pass through to Pydantic AI: `pydantic-ai-harness[anthropic]`, `[cli]`. Some capabilities need their own extra for optional dependencies; each capability's page gives its exact install line. Requires Python 3.11+."
- Quick start: `pip install "pydantic-ai-harness[coder,anthropic]"`. Pax: `uv tool install pydantic-ai-pax`.
- Extras named on this page: `coder`, `anthropic`, `cli`, `skills`, `repair-tool-arguments`; provider via core: `pydantic-ai-slim[openai]`.

### Version policy (exact text)
> "Pydantic AI Harness uses **0.x versioning** to signal API stability, not maturity: the capabilities are tested end-to-end and meant for production use, but their APIs may change between minor releases (0.1 -> 0.2) through renamed parameters, changed defaults, or restructured APIs, with deprecation warnings where practical. Patch releases will not intentionally break existing behavior, and every breaking change is documented in release notes with migration guidance your agent can follow. Keeping the Harness a separate package from Pydantic AI, which has a stricter version policy, lets capabilities change faster than core."

> "On 0.x, each Harness release ships alongside the Pydantic AI release with the same minor and patch number (Harness 0.51.0 ships with Pydantic AI 2.51.0) and pins that exact `pydantic-ai-slim` version, so upgrading the Harness upgrades Pydantic AI with it and every installable pair has been tested together."

After 1.0:
> "From 1.0, the Harness follows the rules of Pydantic AI's version policy: no intentional breaking changes in minor releases, and deprecated functionality is not removed until the next major version. ... Capabilities marked experimental on their page (currently ACP) are excluded until they graduate."

- "**Defaults**: a minor release does not change a default parameter value in a way that changes what an existing agent does ..."
- "**Stored history**: tool names, argument schemas, and the other records a capability writes into message history and reads back on later runs ... A minor release can add optional tool arguments but does not rename or remove a tool, an argument, or a record a capability relies on."
- "**Prompt text**: the wording of instructions, tool descriptions, and other text a capability sends to the model can change in a minor release ... Where a capability accepts its own instructions or descriptions as parameters, passing them keeps your wording fixed."
- "From 1.0, Harness version numbers no longer mirror Pydantic AI's ... Every Harness release still pins the exact `pydantic-ai-slim` release it was tested with".

### Licence, stability, core vs Harness
- Licence: not stated.
- Core vs Harness: "The boundary between the packages is mechanical, not a maturity tier: core ships the capabilities that require model or framework support (provider-native tools like image generation, provider APIs like compaction, deep loop integration like tool search, and fundamentals like thinking, MCP, and web search) and the Harness ships everything else, as a separate package so capabilities can iterate at the speed the field moves while Pydantic AI itself stays lean."
- "Some come with `pydantic-ai` itself, the rest with this package; the **Package** column says which."
- Experimental: "ACP _(experimental, Harness)_".
- When needed: "Reach for this package when your agent should _do_ more than core's lean harness covers: touch files, run code, browse, remember, delegate, or stay coherent through hours-long runs."
- Observability: "Core's Instrumentation capability (or `logfire.instrument_pydantic_ai()`) emits a full trace of every run ... It's standard OpenTelemetry, so any OTLP backend works".
- Workspaces: "Harness capabilities never pick one for you. Attach one, or the run fails at its start and tells you what to attach." "`LocalWorkspace('.')` ... is not a sandbox, so commands can reach anything you can." "`FileSystem`'s `root_dir` limits only the file tools, not `Shell` commands." "Step Persistence's file and SQLite stores, Media's disk and SQLite stores, and Code Mode mounts use paths on the machine running the agent, not the run's workspace."
- Multi-tenant mention: "`SpendLimits(budgets=[Budget(usd=Decimal('100'), window='day')])` refuses the next request once a window is spent" ("For a day or month, per tenant, or across worker processes").

### Full capability list (name — package — description as given)

**Harnesses** ("Complete agent stacks as regular combined capabilities")
- Coder — Harness — "Six coding tools, persistent shell commands, delegation to itself, autonomous guidance, and context controls"
- Researcher — Harness — "A complete web-research stack: search, page fetching, a delegated sub-researcher, and bounded tool output"

**Workspaces** ("Where the agent runs commands and keeps files: this machine, a container, or a sandbox.")
- Local Workspace — Core — "Commands and files in a directory on this machine; no isolation. Adds no tools: pair it with the Files & shell tools or your own"
- Docker Container — Harness — "Commands and files in a local Docker or Podman container"
- Smol Sandbox — Harness — "Commands and files in a smolvm microVM on your own machine; no cloud account"
- BoxLite Sandbox — Harness — "Commands and files in a BoxLite micro-VM on your own machine, with an optional egress allow-list; no cloud account"
- OpenSandbox — Harness — "Commands and files in a sandbox on your own OpenSandbox server, on Docker or Kubernetes"
- Kubernetes Sandbox — Harness — "Commands and files in a sandbox pod from a Kubernetes agent-sandbox warm pool"
- Modal Sandbox — Harness — "Commands and files in an isolated Modal cloud sandbox"
- E2B Sandbox — Harness — "Commands and files in an isolated E2B cloud sandbox"
- Daytona Sandbox — Harness — "Commands and files in an isolated Daytona cloud sandbox"
- Render Sandbox — Harness — "Commands and files in an isolated Render sandbox"
- Sprites Sandbox — Harness — "Commands and files in a persistent Fly.io Sprite"
- boxd Sandbox — Harness — "Commands and files in an isolated boxd cloud machine"
- SSH Workspace — Harness — "Commands and files on a remote host over your `ssh` client, as your SSH user; not sandboxed there"
- Bubblewrapped Workspace — Harness — "Wraps another workspace capability so its commands run in a Linux bubblewrap wrapper on that workspace's host (best-effort convenience, not a security boundary)"

**Files & shell** ("The tools the model uses in the run's workspace, whichever one it is.")
- FileSystem — Harness — "Read, write, edit, list, and search files under a root in the run's workspace, with opt-in ripgrep tools; path-traversal checked, secrets read-only"
- Smart Search — Harness — "Code search by behavior in the run's workspace: plain-English queries, ranked excerpts, judged by any model (a decision model over System One, or TypeSafe's Jev, recommended)"
- Shell — Harness — "Command execution in the run's workspace with allowlists, denylists, timeouts, credential-stripping, and opt-in commands that outlive the run"
- Announce Working Directory — Harness — "Names the workspace's working directory in the instructions, once, for your own tools as well as `FileSystem` and `Shell`"

**Tools & native abilities** ("Abilities the provider executes natively, and connections to any MCP server.")
- MCP — Core — "Connect any MCP server's tools; local by default, provider-native connectors opt-in"
- Image Generation — Core — "Generate and edit images; provider-native where supported, sub-agent fallback elsewhere"

**Integrations** ("Tools from third-party services, most through the service's own hosted MCP server.")
- GitHub — Harness — "Read and change GitHub repositories, issues, pull requests, and other accessible resources."
- Linear — Harness — "Read and change Linear issues, projects, teams, and comments."
- Macroscope — Harness — "Run a local Macroscope code review and hand the findings to the agent"
- LocalStack — Harness — "An emulated AWS environment with AWS CLI tools"
- Google Workspace — Harness — "Use Gmail, Calendar, Drive, and other Google Workspace tools."
- Notion — Harness — "Search and change Notion workspace content."
- Slack — Harness — "Give an agent Slack messages, channels, and canvas tools."
- Day AI — Harness — "Search and update CRM records and meeting context through Day AI's hosted MCP server"
- Grain — Harness — "Search and read meetings, transcripts, and notes, and create clips and tag meetings, through Grain's hosted MCP server"
- Pylon — Harness — "Work with support issues, accounts, and contacts through Pylon's hosted MCP server"
- StackOne — Harness — "Act on linked SaaS accounts (HRIS, ATS, CRM, ...) via StackOne"
- PostHog — Harness — "Query product analytics and manage feature flags, experiments, and dashboards through PostHog's hosted MCP server"
- Logfire MCP — Harness — "Query Logfire telemetry and manage observability resources."
- Ordinal — Harness — "Draft, schedule, and analyze social posts through Ordinal's hosted MCP server"

**Web & research** ("Finding and reading things on the open web.")
- Web Search — Core — "Provider-native search where available, local DuckDuckGo fallback everywhere"
- Web Fetch — Core — "Fetch and read URLs, native or local"
- X Search — Core — "Search X; native on xAI, subagent fallback elsewhere"
- Exa Search — Harness — "Web research via Exa: excerpted search, full-page reads, opt-in cited deep search"
- Exa Agent — Harness — "Delegate open-ended research to the Exa Agent API"
- You.com Search — Harness — "Web search and page reads via You.com: query-relevant excerpts or full-page markdown"
- You.com Research — Harness — "Cited answers and multi-step research via the You.com Answer, Research, and Finance Research APIs"
- Keenable Search — Harness — "Web research via Keenable: excerpted search and full-page reads, keyless and with no extra to install"
- Browser Use — Harness — "Hand web tasks to an autonomous browser-use agent driving a real browser"
- CDP Browser — Harness — "Drive a throwaway Chrome tab with raw DevTools Protocol commands, best from Code Mode"
- Playwright Browser — Harness — "Drive a real Chromium page yourself: navigate, click, type, read, and inspect what the page did"
- Computer Use — Harness — "See and control the desktop of the run's workspace with screenshots, mouse, and keyboard"

**Reasoning, planning & delegation** ("How the agent thinks and divides the work.")
- Thinking — Core — "Provider-adaptive extended thinking at configurable effort"
- Planning — Harness — "Model-owned task plans with a cache-safe live reminder"
- Subagents — Harness — "Delegate self-contained tasks to named child agents"
- Peers — Harness — "Discover and message other agent sessions without controlling their runs"
- Dynamic Workflow — Harness — "The model orchestrates sub-agents from one Python script: fan-out, chain, vote in a single tool call, with hard `max_agent_calls` budgets"
- Advisor — Harness — "Let an executor consult a stronger model mid-run"
- Background Tools — Harness — "Run selected tools concurrently; results arrive as follow-up messages"

**Context management** ("How the agent spends its context window over a long run, and how often it pays for the same tokens.")
- Code Mode — Harness — "The model writes one Python script that calls many tools inside a Monty sandbox: one round-trip instead of N, and intermediate results never enter the context window"
- IPython Code Mode — Harness — "Code Mode with a persistent IPython kernel in place of the Monty sandbox: full CPython and any installed package, with state kept between calls. For local agents only; not a sandbox"
- Tool Bridge — Harness — "Keep the tool list the model sees fixed behind `tool_search`, `tool_describe` and `tool_call`, so the prompt cache holds however many tools sit behind them"
- Tool Search — Core — "Load tool definitions on demand instead of carrying hundreds in every prompt"
- Compaction — Core — "Provider-native compaction on OpenAI and Anthropic; the provider summarizes history server-side"
- Compaction — Harness — "Model-agnostic strategies: tool-result clearing, sliding-window trimming, LLM summarization, tiered; all window-relative, with live usage reporting"
- Tool Output Limits — Harness — "Truncate, spill to a queryable file, or summarize oversized tool returns at the source"
- Warn On Cache Busts — Harness — "Detect prompt-cache prefix collapses between requests, from the provider's own numbers"
- Label Cross Model History — Harness — "Tell the model when earlier assistant turns came from another model, after a model switch or handoff"

**Knowledge & memory** ("What the agent knows and remembers, loaded when relevant instead of carried in every prompt.")
- Memory — Harness — "A persistent, namespaced notebook: bounded prompt injection, on-demand search; in-memory/file/Postgres stores"
- Pixeltable — Harness — "Read-only, allowlisted tools over Pixeltable tables and embedding indexes, plus a Pixeltable `MemoryStore`"
- Conversation Search — Harness — "BM25 search over stored history, including turns compaction dropped"
- Skills — Harness — "Load Agent Skill (`SKILL.md`) instructions on demand"
- Repo Context — Harness — "Start runs oriented: `AGENTS.md`/`CLAUDE.md` + repository structure"
- Report Stale Files — Harness — "Tell the model when a file it read or wrote has since changed or been deleted in the workspace"
- Pydantic AI Docs — Harness — "On-demand Pydantic AI documentation lookup"
- Current Time — Harness — "Today's date, or the current hour, in a time zone you pick, without breaking the prompt cache"

**Control & safety** ("Bounding what the agent may do, and keeping it on-instructions.")
- Repair Tool Arguments — Harness — "Repair malformed JSON tool arguments before schema validation."
- Guardrails — Harness — "Validate/block/redact user input, tool calls, tool results, and output, including secret masking and parallel async guards"
- Goal — Harness — "Require a caller-defined completion check before an unattended run ends"
- Prompt Injection Defender — Harness — "Classify local tool results for indirect prompt injection and optionally withhold high-risk results"
- Artifact Scanning — Harness — "Scan memory files and skills for prompt injection, credential exfiltration, and hidden content before they are stored or loaded"
- Spend Limits — Harness — "Cross-window USD/token budgets and per-response cost tracking, per model and per tenant"
- Ask User — Harness — "Let the model ask the user multiple-choice questions mid-run; you supply the answerer (terminal, web, test)"
- Deny Unanswered — Harness — "Deny approval and question calls that nobody answered by the end of an unattended run, in parent and child agents"
- Tool approval — Core — "Flag tool calls that need human approval before they run"
- Tool Call Judge — Harness — "A second model answers one risk question per tool call and blocks the call before the tool function runs"
- Approval Reviewer — Harness — "A second model answers one risk question per call waiting for approval, approves the low-risk ones, and leaves the rest to a person"
- Permissions — Harness — "Ask a person before file writes and commands, by permission mode: full access, auto (asks before risky commands), or read-only; allow, ask about, or deny tool calls and shell commands by rule"
- Handle Deferred Tool Calls — Core — "Resolve approvals, answers and external results on deferred tool calls inside the run, in place or by waiting for them, durably on Temporal and AWS Lambda"
- System Reminders — Harness — "Cache-safe re-injection of guidance mid-run to counter instruction fade"
- Detect Loops — Harness — "Notice repeated tool calls, results, alternations, or responses, or a response repeating itself as it streams, and nudge the model, stop the run, or call your handler"
- Report Tool Errors — Harness — "Send an exception a tool raises to the model as a failed tool result, so the run continues"
- Tool Budgets — Harness — "Cap calls per tool and per run, and refuse exact repeats, with a tool result the model can act on instead of an exception"
- Report Remaining Budget — Harness — "Tell the model on every request how many requests, tool calls, tokens and dollars its usage limits and spend budgets have left"
- Trajectory Judge — Harness — "A second model reviews the live run every N requests over a sliding token window and steers it mid-run"
- Refine Output — Harness — "Send the agent back to review and revise its output before the run ends"
- Require Verification — Harness — "Send the agent back to run its checks when it tries to finish after editing code without a passing check since its last edit"
- Wrap Up At Limits — Harness — "End the run with a final answer, not `UsageLimitExceeded`, when a usage limit would stop it"

**Self-extension**
- Capability Creation — Harness — "The agent writes, validates, and persists _new capabilities_ during a run; the host loads them into a later run via `load_active(workspace)` and `capabilities=`"

**Execution runtime** ("Outside the loop: how runs persist, survive failures, and get observed and configured in production.")
- Durable execution — Core — "Runs that survive restarts and failures, on nine engines: Temporal, DBOS, Prefect, Restate, Airflow, and the Harness engines AWS Lambda, Absurd, pgtask, and Azure Durable Task below. See the workspace guide for Coder, Shell, and FileSystem"
- AWS Lambda durability — Harness — "Checkpoint model requests and tool calls into AWS Lambda durable function steps"
- Absurd durability — Harness — "Checkpoint model requests, MCP calls, and tool calls into Absurd steps on PostgreSQL"
- pgtask durability — Harness — "Checkpoint model requests, MCP calls, and tool calls into pgtask steps on PostgreSQL"
- Azure Durable Task durability — Harness — "Run model requests, tool calls and durable operations as activities in Durable Task Scheduler orchestrations"
- Render Workflows — Harness — "Run model requests and tool calls as chained task runs with separate retries, timeouts, and compute settings; retrying the task that runs the agent can repeat completed work"
- Step Persistence — Harness — "Save, restore, resume (`continue_run`), and fork (`fork_run`) runs; file/SQLite/Mongo backends"
- Model Fallback — Core — "Fall back to other models when a model request fails or its response is rejected, within the run's own request step"
- Model Router — Harness — "Let another model pick the run's model from a named menu, once per run or per step, with a declared default"
- Instrumentation — Core — "OpenTelemetry GenAI spans for every model and tool call; the raw material for Logfire traces"
- Managed Prompt — Harness — "Back instructions with a Logfire-managed prompt; version and roll out without redeploying"
- Thread Executor — Core — "Run sync tools on a shared thread pool"

**Listed in prose after the tables**
- Core "loop-customization capabilities for production servers": Select Model, Resolve Model ID, Prepare Tools / Prepare Output Tools, Prefix Tools, Set Tool Metadata, Include Tool Return Schemas, Process History, Process Event Stream, Reinject System Prompt, Raise Content Filter Error.
- Interfaces: ACP "_(experimental, Harness)_ serves it to editors like Zed over the Agent Client Protocol"; core "web chat UI", "legacy CLI", "frontend adapters (AG-UI, Vercel AI)", "realtime voice"; Pax "in its own package, is the terminal interface, as a TUI or headless with `pax -p \"...\"`".
- "Community packages extend the same capability system further; see third-party capabilities."

**"From problem to capability" table (additional one-liners)**
- `OutputGuardrail`: "Its `guard` returns `GuardrailResult.retry(...)` to send the output back to the model, or `False` to raise `OutputBlocked`. `retry` needs `run()`: under `run_stream()` it raises `UnexpectedModelBehavior`."
- `ToolOutputLimits`: "By default, a result of 10,000 characters or more spills to a file in the run's workspace ... If the write fails, the result is truncated to 4,000 characters. Without a workspace, pass `store=LocalFileOverflowStore()`."
- Core `UsageLimits` / `SpendLimits`: "pass `usage_limits=UsageLimits(cost_limit=Decimal('5'))`"; `SpendLimits` "For a day or month, per tenant, or across worker processes".
- `ReportRemainingBudget(spend_limits=spend)`.
- `ToolBudgets(per_tool={'web_search': 3}, refuse_repeats={'web_search'})`; "`UsageLimits.tool_calls_limit` stays the hard ceiling."
- `DetectLoops`: "The default `action='nudge'` adds a system prompt asking the model to change approach; `action='error'` stops the run with `LoopDetectedError`."
- `ReportToolErrors`: "`ModelRetry`, `ToolFailed` and approvals keep their meaning".
- `RepairToolArguments`: "Runs `json-repair` on the arguments before validation"; "install the `repair-tool-arguments` extra".
