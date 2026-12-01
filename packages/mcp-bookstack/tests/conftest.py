"""Tests marked ``bookstack`` run against the development seed's BookStack, from ``scripts/test-layer mcp-bookstack``,
which sets ``COWORKERS_TEST_BOOKSTACK_URL`` and ``COWORKERS_TEST_BOOKSTACK_TOKEN`` (an admin's token) and creates the
``Platform tests`` book, readable only by the ``Platform testers`` role. Without them they're skipped."""

from __future__ import annotations

import os

import pytest

URL = os.environ.get("COWORKERS_TEST_BOOKSTACK_URL")
TOKEN = os.environ.get("COWORKERS_TEST_BOOKSTACK_TOKEN")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if URL and TOKEN:
        return
    skip = pytest.mark.skip(reason="needs BookStack: run scripts/test-layer mcp-bookstack")
    for item in items:
        if "bookstack" in item.keywords:
            item.add_marker(skip)
