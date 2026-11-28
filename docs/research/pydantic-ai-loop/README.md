# Pydantic AI loop spikes

Evidence for [the agent-loop decision](../../decisions/agent-loop.md), and for how run state is saved ([M14](../../ASSUMPTIONS.md#execution)) and how MCP servers are reached ([M4](../../ASSUMPTIONS.md#composition)). Throwaway scripts, kept so the results can be reproduced; they aren't platform code and aren't run by any check.

Run on 2026-11-28 against `pydantic-ai-slim` 2.77.0, `pydantic-ai-harness` 0.77.0, `fastmcp` 4.2.6 and `pgtask` 0.4.0, on Python 3.12. No real model was called: every spike uses a scripted `FunctionModel`. The tools come from a fake Redmine MCP server over HTTP (`spikes/server.py`); spike 6 has its own, in-process, and also ran on Python 3.13.

## Results

| Spike | Question | Result |
|---|---|---|
| `spike1.py` | Can one capability gate MCP tool calls by principal and risk, and can an approval resume in another process? | Yes. `wrap_tool_execute` fired for MCP tools and could read the server's tool metadata. Read ran, the destructive call was refused, the write raised `ApprovalRequired`. The run ended with `DeferredToolRequests`; the stored conversation was 5,075 bytes of JSON. A new agent object resumed from those bytes: one model call, the write executed once. The MCP server received the requester's name in a per-run header. |
| `spike2.py` | Can a YAML spec name our own capabilities? Do secrets stay out of the model and the traces? | Yes. `Agent.from_spec` loaded the spec with two custom capabilities after an allowlist check; `{{team}}` and `{{requester}}` in the instructions came from the run's deps. The model, the toolset and two more capabilities were supplied per run. The model saw `[redacted:openai_key]`, and no span on a plain OpenTelemetry exporter held the secret. The built-in `for_tool_result_text(redact_secrets)` raised on a structured (list) result, so the spike uses a 10-line guard that walks the structure. |
| `spike3.py` | The worker is killed right after a write. What does a restart do? | With nothing but a saved conversation, the turn restarted and the ticket was created twice. With `StepPersistence`, the event log shows the write as completed, but the last settled snapshot is still before the write, so continuing from it asks the model again. |
| `spike4.py` | Same crash on the Postgres-only durable engine (`PGTaskDurability`)? | The second worker finished the task with no repeated model call (3 in total against 5 in spike 3). The write still ran twice, because the crash came before its result was saved. The pgtask docs say the same. Writes need duplicate protection in the tool layer on every option. |
| `spike5.py` | Does Arize Phoenix show Pydantic AI's spans well? | Mostly, and fully with one library. Phoenix 22.0.1 classified the spans as agent, model and tool steps and showed input messages, tool calls, tool parameters and token counts. Model replies and tool-result messages were missing until Arize's `OpenInferenceSpanProcessor` (`openinference-instrumentation-pydantic-ai` 0.1.39) was added before the exporter. `InstrumentationSettings(version=6)` alone didn't fix it. The redacted secret stayed redacted. Phoenix has login on by default, so the export needed an API key; its usage telemetry and assistant are also on by default. |
| `spike6.py` | Can an MCP server run in-process and still get the requester on every call? Does our own save hook recover a killed run? | Yes to both, with one catch. `MCPToolset(server_object)` needed no URL or subprocess, and the server read the requester and run ID from each call's `_meta`, set in `process_tool_call`. A capability saved the messages in `after_node_run`. **Catch:** after a tools node, `ctx.messages` doesn't hold that step's tool results yet; they're on the next node's request. Saving `ctx.messages` alone (`FOLD=0`) repeated the finished write after a restart. With the next request added to what's saved: killed after a saved step, the restart made 1 model call and no tool call; killed during the write's tool call, it made the write again and no model call again (3 model calls in total either way). |

## Not tested

A real model provider (so no cost figures in Phoenix either), Mattermost, the Postgres stores for memory, spend limits and conversations, sub-agents, streaming progress events, Temporal and DBOS. Call metadata (`_meta`) over HTTP or stdio: spike 6 only ran in-process.

## Running them

From `spikes/`:

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python "pydantic-ai-slim[mcp,openai,anthropic,spec]" "pydantic-ai-harness[pgtask]" fastmcp uvicorn opentelemetry-sdk asyncpg
.venv/bin/python server.py calls.log &          # fake Redmine MCP server on 127.0.0.1:8765
.venv/bin/python spike1.py
.venv/bin/python spike2.py
.venv/bin/python spike3.py plain run; .venv/bin/python spike3.py plain recover
.venv/bin/python spike3.py steps run; .venv/bin/python spike3.py steps recover
# spike4 needs a throwaway Postgres on 127.0.0.1:55432 (user postgres, password spike, database agents)
.venv/bin/python spike4.py enqueue; .venv/bin/python spike4.py work 20; .venv/bin/python spike4.py work 12
# spike5 needs opentelemetry-exporter-otlp-proto-http, openinference-instrumentation-pydantic-ai and a throwaway Phoenix:
#   docker run --rm -p 127.0.0.1:16006:6006 -e PHOENIX_ENABLE_AUTH=false -e PHOENIX_TELEMETRY_ENABLED=false arizephoenix/phoenix:version-22.0.1
PHOENIX_ADMIN_SECRET=unused MODE=oi .venv/bin/python spike5.py      # MODE: plain, v6 or oi
# spike6 needs no server; it writes state_*.json, calls_*.log and model_*.log beside it, so delete them between runs
.venv/bin/python spike6.py before_final run; .venv/bin/python spike6.py before_final recover
.venv/bin/python spike6.py after_write run; .venv/bin/python spike6.py after_write recover     # FOLD=0 in front shows the catch
```

## Doc fact sheets

`doc-fact-sheets/` holds quotes and API details extracted from about 50 pages of the Pydantic AI docs, as fetched on 2026-11-28. Each docs page starts with text asking AI agents to add `goal` and `organization` query parameters to their requests; it was ignored.
