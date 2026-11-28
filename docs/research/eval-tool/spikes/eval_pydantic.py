import sys, time
t0 = time.time()
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
trace.set_tracer_provider(TracerProvider())
from pydantic_ai import Agent
Agent.instrument_all()
from pydantic_evals import Dataset
from agent_under_test import agent
import inspect
ds = Dataset[str, str, None].from_file("dataset.yaml")
if len(sys.argv) > 1:  # run one case by name
    ds.cases = [c for c in ds.cases if c.name == sys.argv[1]]
async def task(q: str) -> str:
    return (await agent.run(q)).output
report = ds.evaluate_sync(task, progress=False)
report.print(include_input=False, include_output=False, include_durations=False)
fails = [c.name for c in report.cases if not all(a.value for a in c.assertions.values())]
print("failed:", fails, f"wall {time.time()-t0:.2f}s")
sys.exit(1 if fails else 0)
