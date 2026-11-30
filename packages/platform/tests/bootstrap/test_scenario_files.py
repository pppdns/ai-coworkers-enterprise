"""The scenario seed's files (D19): they load, every reference points back to an object that
exists by then, and a reference is rendered from the ledger."""

from pathlib import Path

import pytest

from coworkers_platform.bootstrap import ScenarioError, load_scenarios, render

SEED = Path(__file__).parents[4] / "scenario-seed"


def test_the_repos_scenarios_load_with_their_references_in_order() -> None:
    scenarios = load_scenarios(SEED)
    ids = [s.id for s in scenarios]
    assert len(ids) == len(set(ids))
    assert {"UC1", "UC2", "UC3", "UC4", "UC6", "UC7", "UC8"} <= {i.split("-")[0] for i in ids}


def test_a_reference_forward_or_unknown_fails(tmp_path: Path) -> None:
    (tmp_path / "UC9.yaml").write_text(
        "version: 1\nscenarios:\n  - id: UC9-01\n    about: x\n    objects:\n"
        "      - key: thread\n        mattermost_thread:\n          channel: c\n"
        "          posts: [{by: a.b, text: 'see #{UC9-01.ticket}'}]\n"
    )
    with pytest.raises(ScenarioError, match="before it exists"):
        load_scenarios(tmp_path)
    assert render("#{UC7-01.legal}", {("UC7-01", "legal"): "512"}) == "#512"
    with pytest.raises(ScenarioError, match="no object"):
        render("#{UC7-01.legal}", {})
