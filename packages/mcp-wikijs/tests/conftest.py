"""Tests marked ``wikijs`` run against the development seed's Wiki.js, from
``scripts/test-layer mcp-wikijs``, which sets ``COWORKERS_TEST_WIKIJS_URL`` and
``COWORKERS_TEST_WIKIJS_TOKEN`` (an admin's credential) and makes the throwaway place they
write to. Without them they're skipped."""

from __future__ import annotations

import os

import pytest

URL = os.environ.get("COWORKERS_TEST_WIKIJS_URL")
TOKEN = os.environ.get("COWORKERS_TEST_WIKIJS_TOKEN")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if URL and TOKEN:
        return
    skip = pytest.mark.skip(reason="needs Wiki.js: run scripts/test-layer mcp-wikijs")
    for item in items:
        if "wikijs" in item.keywords:
            item.add_marker(skip)
