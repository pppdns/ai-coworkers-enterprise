"""Tests marked ``mm_reads`` run against the development seed's Mattermost, from ``scripts/test-layer mcp-mattermost``,
which sets ``COWORKERS_TEST_MM_URL`` and ``COWORKERS_TEST_MM_ADMIN_TOKEN`` (an admin's session token); the
tests make their own channels. Without them they're skipped."""

from __future__ import annotations

import os

import pytest

URL = os.environ.get("COWORKERS_TEST_MM_URL")
TOKEN = os.environ.get("COWORKERS_TEST_MM_ADMIN_TOKEN")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if URL and TOKEN:
        return
    skip = pytest.mark.skip(reason="needs Mattermost: run scripts/test-layer mcp-mattermost")
    for item in items:
        if "mm_reads" in item.keywords:
            item.add_marker(skip)
