# Decision: evals use pydantic-evals, run through pytest

- **Status:** decided on 2026-11-28. Answers [AQ16](../ARCHITECTURE.md#open-design-questions).
- **Recorded in:** [M27](../ASSUMPTIONS.md#observability-and-quality).
- **Confidence:** medium-high. Tested on a scripted agent only; no real model, no team-written cases yet.

## Decision

- **pydantic-evals** provides the eval cases, the checks and the LLM grader.
- **pytest runs them.** Its standard options then give one-case runs (`-k`) locally, and an exit code and a JUnit report (`--junitxml`) in CI. The wrapper isn't built or tested yet.
- **Teams write cases as YAML** next to each platform agent's spec in the config repo ([M41](../ASSUMPTIONS.md#delivery)). They can use the built-in checks by name. Custom checks are Python and live in the platform, not in the config repo.
- **The run calls the platform's own runner,** so an eval goes through the same spec compiler, capabilities, policy and tool gateway as a real run.

## Why

- **Same code path as production.** Evals run in process on the real pipeline, with the scripted fake model ([M37](../ASSUMPTIONS.md#verification)) or a real one. No provider wrapper or second process.
- **The tool-call checks need no model.** `ToolCorrectness`, `TrajectoryMatch`, `ArgumentCorrectness` and `MaxToolCalls` read the run's OpenTelemetry spans in memory. They worked with the plain OpenTelemetry SDK, without the Logfire SDK or an account (tested).
- **The LLM grader is a Pydantic AI model,** so its calls can go through the model gateway ([M28](../ASSUMPTIONS.md#observability-and-quality)) and follow the same provider and data policy ([Q2](../ASSUMPTIONS.md#q2-llm-provider-and-data-policy)).
- **The same checks can grade live runs later.** The `OnlineEvaluation` capability attaches them to agent runs with a sample rate ([F18](../FUTURE_WORK.md#f18-online-evals)).
- **Fast:** in the test below, a one-case run took about 1.4 s, including startup, against about 6 s for Promptfoo.
- **One upgrade path.** pydantic-evals is released with Pydantic AI and pins the same version, so both move in one bump.

## What we build ourselves

- **The pass threshold per agent.** A small check over the report (about ten lines), since pydantic-evals scores but doesn't gate.
- **A loader for team-written YAML,** registering our custom check types.
- **Approval cases check the pending request.** A call waiting for approval never counts as a tool call in the trajectory checks, so those cases look at the deferred tool requests the run returns instead.

## Alternatives

| Option | For | Against |
|---|---|---|
| **pydantic-evals** | In process, model-free trajectory checks, grader through our gateway, online evals as a capability | No command-line runner, cache, viewer or threshold; pytest and our own code fill the gaps |
| Promptfoo (0.126, MIT) | YAML-first, local web viewer, response cache, watch mode, pass-rate threshold and JUnit output; trajectory checks over OpenTelemetry work with Pydantic AI's spans (tested) | Needs Node 22 and about 650 MB of packages (measured in the test below). Calls our agent through a Python worker process. Its graders bypass our model gateway. Its indirect-injection, data-exfiltration, BOLA and MCP red-team generators run only on Promptfoo's cloud in the open-source edition, which would send restricted seed content out. OpenAI announced buying it in March 2026 |
| Arize Phoenix experiments | Results next to the traces, in the Phoenix we already run; a pytest plugin | No YAML datasets; online evals on live traces aren't released in v22; its tool-call checks are LLM judges |
| Inspect AI | Strong viewer and fake model | With Pydantic AI, tools run by the agent only show up in the model calls; no trajectory check or pass threshold found |
| DeepEval | Pytest-style runner, tool-call metric, local red teaming | Telemetry on by default; online evals and dashboards need its cloud; no YAML datasets |
| Our own runner | Full control | Rebuilds what pydantic-evals already has |

## What was tested

One scripted Pydantic AI agent (search tickets, then file one), three cases including one that fails on purpose, run through both pydantic-evals and Promptfoo. pydantic-evals was tested on 2.77.0 and on 2.71.0, the newest release older than 7 days. Scripts and notes: [research/eval-tool/](../research/eval-tool/README.md).

| Question | pydantic-evals | Promptfoo |
|---|---|---|
| YAML cases with built-in checks | Yes | Yes |
| Tool-call order checked from spans | Yes, in memory | Yes, through its trace receiver and the `traceparent` it passes in |
| A failing case fails the run | Our check over the report | Exit code 100 |
| One case, fake model | About 1.4 s | About 6 s |

**Not tested:** a real model, the LLM grader, `OnlineEvaluation`, the pytest wrapper, and Gitea Actions.

## When to revisit

- **Teams want to compare prompts or models side by side:** add Phoenix experiments for the results, or Promptfoo's viewer for that job only.
- **Generated red-team attacks are wanted:** look at a red-team tool that runs fully locally. Promptfoo needs its paid on-premises edition for that.
- **pydantic-evals stops being released with Pydantic AI,** or the agent loop changes ([agent-loop.md](agent-loop.md)).
