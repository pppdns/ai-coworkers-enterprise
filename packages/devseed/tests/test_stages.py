"""What ``scripts/seed up`` does with a tool (R7): content is written only on the bare structure,
whatever the tool held before, and a tool already holding the content is left alone."""

from __future__ import annotations

import pytest

from coworkers_devseed.snapshot import CONTENT, STRUCTURE, Step, decide

S, C = "s1", "c1"
BARE, WRITTEN = f"{STRUCTURE}:{S}", f"{CONTENT}:{C}"
BOTH = frozenset({STRUCTURE, CONTENT})
ONLY_S = frozenset({STRUCTURE})
NONE = frozenset[str]()
RESEED = Step(remove=True, seed=True, write=True)


@pytest.mark.parametrize(
    ("writer", "stage", "empty", "volumes", "held", "snapshots", "step"),
    [
        # a tool with content
        (True, CONTENT, False, True, WRITTEN, BOTH, Step(note="content up to date")),
        (True, CONTENT, True, False, None, BOTH, Step(load=CONTENT, note="restored its content snapshot")),
        (True, CONTENT, False, True, f"{CONTENT}:old", ONLY_S, Step(load=STRUCTURE, write=True, note="restored its structure snapshot")),
        (True, CONTENT, False, True, BARE, ONLY_S, Step(seed=True, write=True)),
        # unknown contents (a write cut short leaves no marker): never written on
        (True, CONTENT, False, True, None, ONLY_S, Step(load=STRUCTURE, write=True, note="restored its structure snapshot")),
        (True, CONTENT, False, True, None, NONE, RESEED),
        (True, CONTENT, False, True, f"{CONTENT}:old", NONE, RESEED),
        # a load cut short, and nothing matches: start from empty volumes, not the half-loaded
        (True, CONTENT, True, True, None, NONE, RESEED),
        (True, CONTENT, True, False, None, NONE, Step(seed=True, write=True)),
        # --stage structure never reconciles over content
        (True, STRUCTURE, False, True, WRITTEN, ONLY_S, Step(load=STRUCTURE, note="restored its structure snapshot")),
        (True, STRUCTURE, False, True, WRITTEN, NONE, Step(remove=True, seed=True)),
        (True, STRUCTURE, False, True, BARE, ONLY_S, Step(seed=True)),
        # a tool without content: reconciled in place (R6)
        (False, CONTENT, True, False, None, ONLY_S, Step(load=STRUCTURE, note="restored its structure snapshot")),
        (False, CONTENT, False, True, None, ONLY_S, Step(seed=True)),
        (False, CONTENT, True, True, None, NONE, Step(remove=True, seed=True)),
    ],
)  # fmt: skip
def test_content_is_written_only_on_the_bare_structure(
    writer: bool,
    stage: str,
    empty: bool,
    volumes: bool,
    held: str | None,
    snapshots: frozenset[str],
    step: Step,
) -> None:
    got = decide(
        writer=writer,
        stage=stage,
        empty=empty,
        volumes=volumes,
        held=held,
        structure=S,
        content=C if writer and stage == CONTENT else None,
        snapshots=snapshots,
    )
    assert got == step
