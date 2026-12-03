"""Tests marked ``linear`` run against a Linear test workspace (R19b), from ``scripts/test-layer
mcp-linear``, which needs ``COWORKERS_TEST_LINEAR_*`` in the environment (the list is in
``packages/mcp-linear/AGENTS.md``). Without them they're skipped."""

from __future__ import annotations

import os

import pytest

NEEDED = ("APP", "BOT_APP", "TEAM", "MEMBER", "OUTSIDER")
READY = all(os.environ.get(f"COWORKERS_TEST_LINEAR_{name}") for name in NEEDED)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if READY:
        return
    skip = pytest.mark.skip(
        reason="needs a Linear test workspace: run scripts/test-layer mcp-linear"
    )
    for item in items:
        if "linear" in item.keywords:
            item.add_marker(skip)
