"""Tests marked ``redmine`` run against the development seed's Redmine, from ``scripts/test-layer
mcp-redmine``, which sets ``COWORKERS_TEST_REDMINE_URL`` and ``COWORKERS_TEST_REDMINE_API_KEY`` (an admin's
key) and creates the private ``platform-tests`` project. Without them they're skipped."""

from __future__ import annotations

import os

import pytest

URL = os.environ.get("COWORKERS_TEST_REDMINE_URL")
KEY = os.environ.get("COWORKERS_TEST_REDMINE_API_KEY")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if URL and KEY:
        return
    skip = pytest.mark.skip(reason="needs Redmine: run scripts/test-layer mcp-redmine")
    for item in items:
        if "redmine" in item.keywords:
            item.add_marker(skip)
