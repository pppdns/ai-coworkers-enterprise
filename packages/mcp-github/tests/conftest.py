"""Tests marked ``github`` run against a GitHub test org (R19b), from ``scripts/test-layer
mcp-github``, which needs ``COWORKERS_TEST_GITHUB_*`` in the environment (the list is in
``packages/mcp-github/AGENTS.md``). Without them they're skipped."""

from __future__ import annotations

import os

import pytest

NEEDED = ("ORG", "APP", "BOT_APP", "REPO", "MEMBER", "OUTSIDER")
READY = all(os.environ.get(f"COWORKERS_TEST_GITHUB_{name}") for name in NEEDED)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if READY:
        return
    skip = pytest.mark.skip(reason="needs a GitHub test org: run scripts/test-layer mcp-github")
    for item in items:
        if "github" in item.keywords:
            item.add_marker(skip)
