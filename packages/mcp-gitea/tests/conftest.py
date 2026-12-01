"""Tests marked ``gitea`` run against the development seed's Gitea, from ``scripts/test-layer mcp-gitea``,
which sets ``COWORKERS_TEST_GITEA_URL`` and ``COWORKERS_TEST_GITEA_TOKEN`` (an admin's token) and creates the
private ``meterwise/platform-tests`` repo. Without them they're skipped."""

from __future__ import annotations

import os

import pytest

URL = os.environ.get("COWORKERS_TEST_GITEA_URL")
TOKEN = os.environ.get("COWORKERS_TEST_GITEA_TOKEN")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if URL and TOKEN:
        return
    skip = pytest.mark.skip(reason="needs Gitea: run scripts/test-layer mcp-gitea")
    for item in items:
        if "gitea" in item.keywords:
            item.add_marker(skip)
