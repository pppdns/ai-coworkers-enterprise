"""Every eval case names data the development seed has: its thread, its requester (a current
person; a schedule's case has none), and every ``{ref:}`` and ``{date:}`` it uses. A typo here otherwise shows only in a
paid run. Offline; tests may read the seed (D34 keeps only product code away from it)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from coworkers_devseed import content, structure
from coworkers_platform.evals import CaseSpec, load_suites

ROOT = Path(__file__).parents[4]
SEED = structure.load(ROOT / "dev" / "seed")
CONTENT = content.load(ROOT / "dev" / "seed", SEED.org)
THREADS = {t.key for f in CONTENT.chat for t in f.threads}
PEOPLE = {p.login for p in SEED.people if p.active}
# Every case resolves its tool checks against the primary connector of each type, as a plain
# run does; scripts/eval --swap checks the others when it loads.
CASES = [
    (s.name, c)
    for s in load_suites(ROOT / "agents", enabled=content.TOOL_OF_TYPE.values())
    for c in s.cases
]


@pytest.mark.parametrize(("suite", "case"), CASES, ids=[f"{s}:{c.name}" for s, c in CASES])
def test_a_case_names_what_the_seed_has(suite: str, case: CaseSpec) -> None:
    assert case.thread is None or case.thread in THREADS, f"no thread {case.thread}"
    assert case.schedule or case.requester in PEOPLE, f"{case.requester} isn't a current person"
    text = case.model_dump_json()
    for kind, value in re.findall(r"\{(ref|date):([^\s}]+)\}", text):
        assert kind == "date" or value in CONTENT.links, f"{{ref:{value}}} names nothing"
    CONTENT.render(case.request, "chat", dict.fromkeys(content.TOOL_OF_TYPE.values(), ""))
