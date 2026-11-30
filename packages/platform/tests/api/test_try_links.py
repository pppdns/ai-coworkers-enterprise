"""The README's links to the scenario seed's threads: a scenario redirects to its thread's
permalink on the public Mattermost URL, the thread even when it has other Mattermost objects; one
without a thread, or an unknown one, is a 404."""

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from coworkers_platform.api import create_app
from coworkers_platform.connectors import MattermostSettings
from coworkers_platform.settings import Settings

pytestmark = pytest.mark.db


@pytest.mark.parametrize(
    ("scenario", "public_url", "location"),
    [
        ("UC2-01", "http://localhost:8065/", "http://localhost:8065/foo/pl/post2"),
        ("UC4-01", "http://localhost:8065", None),  # only a Gitea object, no thread
        ("UC9-01", "http://localhost:8065", None),  # not in the ledger
        ("UC2-01", None, None),  # no Mattermost
    ],
)
def test_a_scenario_link_reaches_its_thread(
    db_url: str, scenario: str, public_url: str | None, location: str | None
) -> None:
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO scenario_objects (scenario, key, system, ref) VALUES"
            " ('UC2-01', 'page', 'bookstack', '7'), ('UC2-01', 'thread', 'mattermost', 'post2'),"
            " ('UC2-01', 'answer', 'mattermost', 'post1'), ('UC4-01', 'review', 'gitea', '3')"
        )
    settings = Settings(database_url=SecretStr(db_url))
    mattermost = MattermostSettings(
        enabled=True, url="http://mm", team="foo", public_url=public_url
    )
    enabled = {"mattermost": mattermost} if public_url else {}
    with TestClient(create_app(settings, enabled), follow_redirects=False) as client:
        response = client.get(f"/try/{scenario}")
    if location is None:
        assert response.status_code == 404
    else:
        assert response.status_code == 302
        assert response.headers["location"] == location
