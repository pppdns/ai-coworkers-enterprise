"""Cases on one thread run one after another (a named past regression): a ticket one case files
from the thread, until its undo, made the other case find it and rightly file nothing."""

from __future__ import annotations

import asyncio
from collections import Counter
from types import SimpleNamespace
from typing import Any, cast

from coworkers_platform.evals import runner
from coworkers_platform.evals.cases import CaseSpec, Expect
from coworkers_platform.evals.checks import Outcome


async def test_cases_on_one_thread_never_overlap_and_others_still_do() -> None:
    running: Counter[str | None] = Counter()
    most: Counter[str | None] = Counter()

    async def run_case(_suite: Any, case: CaseSpec) -> Outcome:
        running[case.thread] += 1
        most[case.thread] = max(most[case.thread], running[case.thread])
        await asyncio.sleep(0.02)
        running[case.thread] -= 1
        return Outcome(reply="ok", status="done", restricted=False)

    def case(name: str, thread: str | None) -> CaseSpec:
        return CaseSpec(
            name=name, thread=thread, requester="someone", request="hi", expect=Expect()
        )

    env = SimpleNamespace(
        models=SimpleNamespace(resolve=lambda _entry: None),
        data=SimpleNamespace(render=lambda text: text),
        settings=SimpleNamespace(models={}),
        run_case=run_case,
    )
    suite = SimpleNamespace(
        name="team/agent",
        agent=SimpleNamespace(spec=SimpleNamespace(model="entry")),
        # The thread-less cases first, so they take concurrency slots before any case waits.
        cases=[case(f"free-{i}", None) for i in range(3)]
        + [case("a1", "shared"), case("a2", "shared"), case("a3", "shared")],
    )

    result = await runner.run_suite(cast(Any, env), cast(Any, suite))

    assert all(r.passed for r in result.cases), result.cases
    assert most["shared"] == 1
    assert most[None] > 1  # cases without a thread still run side by side
