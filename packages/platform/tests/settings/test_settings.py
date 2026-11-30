"""Every secret the app loads is handed to the redactor (D13)."""

from pathlib import Path

import pytest

from coworkers_platform.settings import load_settings


def test_loaded_secrets_are_listed_for_redaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secrets_dir, phoenix_dir = tmp_path / "platform", tmp_path / "phoenix"
    secrets_dir.mkdir()
    phoenix_dir.mkdir()
    (secrets_dir / "phoenix_api_key").write_text("phoenix-key-value-1\n")
    (secrets_dir / "redaction_key").write_text("redaction-key-value-2")
    (secrets_dir / "secrets_key").write_text("secrets-key-value-5")
    (phoenix_dir / "admin_secret").write_text("admin-secret-value-3")
    monkeypatch.setenv("COWORKERS_DATABASE_URL", "postgresql://app:db-password-4@db:5432/app")
    monkeypatch.setenv("COWORKERS_SECRETS_DIR", str(secrets_dir))
    monkeypatch.setenv("COWORKERS_PHOENIX_SECRETS_DIR", str(phoenix_dir))

    values = {v for v, _ in load_settings().secret_values()}

    assert {
        "phoenix-key-value-1",
        "redaction-key-value-2",
        "admin-secret-value-3",
        "db-password-4",
        "secrets-key-value-5",
    } <= values


def test_platform_admins_are_a_comma_separated_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COWORKERS_DATABASE_URL", "postgresql://app@db/app")
    monkeypatch.setenv("COWORKERS_PLATFORM_ADMINS", "admin, ops.lead,")
    assert load_settings().platform_admins == ["admin", "ops.lead"]


def test_missing_secret_files_are_fine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COWORKERS_DATABASE_URL", "postgresql://app@db/app")
    monkeypatch.setenv("COWORKERS_SECRETS_DIR", str(tmp_path))
    s = load_settings()
    assert s.phoenix_api_key is None
    assert s.redaction_key is None
