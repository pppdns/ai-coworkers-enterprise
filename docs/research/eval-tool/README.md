# Eval tool research

- **Question:** which tool runs the platform-agent evals ([AQ16](../../ARCHITECTURE.md#open-design-questions)): pydantic-evals, Promptfoo, Arize Phoenix experiments, Inspect AI or DeepEval.
- **Date:** 2026-11-28.
- **Outcome:** pydantic-evals, run through pytest ([decisions/eval-tool.md](../../decisions/eval-tool.md)).

## Contents

- [notes/tool-facts.md](notes/tool-facts.md): versions, licences, features and limits of each tool, with sources. Collected by a research subagent; **V** marks facts checked against a primary source, **U** unverified ones. The decisive points were checked again by hand: the remote-only list of Promptfoo red-team plugins (in its package code), the pydantic-evals version pin, and the trajectory checks in both tools (the scripts below).
- [spikes/](spikes/): the throwaway scripts. One scripted Pydantic AI agent, three cases, one failing on purpose.
  - `agent_under_test.py`: the agent, with a `FunctionModel` and two tools.
  - `dataset.yaml` and `eval_pydantic.py`: pydantic-evals. An optional argument runs one case by name.
  - `provider.py` and `promptfooconfig.yaml`: Promptfoo, with its Python provider and trace receiver.

## Running the scripts

From `spikes/`, in a virtualenv at `.venv` with `pydantic-evals`, `opentelemetry-sdk` and `opentelemetry-exporter-otlp-proto-http`:

```sh
.venv/bin/python eval_pydantic.py                     # all cases; exits 1 if an assertion fails
PROMPTFOO_DISABLE_TELEMETRY=1 PROMPTFOO_DISABLE_UPDATE=1 \
  npx promptfoo@0.126.0 eval --no-cache               # exits 100 if a case fails
```

Tested versions: pydantic-evals 2.77.0 and 2.71.0, Promptfoo 0.126.0 on Node 24.
