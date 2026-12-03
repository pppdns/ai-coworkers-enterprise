"""The redaction detectors (D13): what is masked, what is left alone."""

import json

import pytest

from coworkers_platform.telemetry import Redactor

KEY = b"k" * 32

# Fake secrets in real formats. None of them is a live credential.
ANTHROPIC = "sk-ant-api03-" + "A1b2C3d4E5f6G7h8I9j0" * 3
OPENAI = "sk-proj-" + "Zx9Yw8Vu7Ts6Rq5Po4Nm" * 2
VERCEL = "vck_" + "a1B2c3D4e5F6g7H8i9J0k1L2"
GITHUB = "ghp_" + "a" * 36
GITHUB_APP = "ghs_" + "b1" * 18  # an installation token (R19)
LINEAR = "lin_oauth_" + "c2" * 32
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJhcHAifQ.c2lnbmF0dXJlLXZhbHVl"
PEM = "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASC\n-----END PRIVATE KEY-----"
CARD = "4111 1111 1111 1111"  # Visa test number, passes Luhn
IBAN = "GB82 WEST 1234 5698 7654 32"  # the standard example IBAN, passes mod 97


@pytest.mark.parametrize(
    ("text", "secret", "kind"),
    [
        (f"key={ANTHROPIC}", ANTHROPIC, "api_key"),
        (f"openai {OPENAI} end", OPENAI, "api_key"),
        (f"vercel: {VERCEL}", VERCEL, "api_key"),
        (f"push with {GITHUB}", GITHUB, "api_key"),
        (f"token {GITHUB_APP} expires", GITHUB_APP, "api_key"),
        (f"linear {LINEAR}", LINEAR, "api_key"),
        (f"Authorization: Bearer {JWT}", JWT, "jwt"),
        ("Authorization: Bearer opaque-token-value-123", "opaque-token-value-123", "auth"),
        ("Authorization: Token abc123:def456ghi", "abc123:def456ghi", "auth"),
        ('{"authorization": "Basic dXNlcjpwYXNzd29yZA=="}', "dXNlcjpwYXNzd29yZA==", "auth"),
        ("curl -H 'Bearer 7f3a9c2e1b4d8f60a5e2'", "7f3a9c2e1b4d8f60a5e2", "auth"),
        (
            'GET /console/auth/callback?code=of7fo9rmqjy49gw&state=cz36 HTTP/1.1" 403',
            "of7fo9rmqjy49gw",
            "auth",
        ),
        (f"key:\n{PEM}\n", PEM, "private_key"),
        ("postgresql://coworkers_platform:s3cr3t-pass@postgres:5432/db", "s3cr3t-pass", "password"),
        (f"card {CARD} on file", CARD, "card_number"),
        (f"pay to {IBAN} today", IBAN, "iban"),
        ("ssn 078-05-1120 here", "078-05-1120", "government_id"),
    ],
)
def test_formats_are_masked(text: str, secret: str, kind: str) -> None:
    out = Redactor(KEY).redact_text(text)
    assert secret not in out
    assert f"[REDACTED:{kind}:" in out


@pytest.mark.parametrize(
    "text",
    [
        "commit 9fceb02d0ae598e95dc970b74767f19372d61af8 fixed it",  # git SHA
        "ticket 1700000000000 opened",  # epoch milliseconds
        "4111 1111 1111 1112",  # card-shaped, fails Luhn
        "GB82 WEST 1234 5698 7654 33",  # IBAN-shaped, fails mod 97
        "the token is missing",  # the word, not a credential
        "A basic understanding of Redmine helps.",  # prose after an auth scheme's name
        "The token received from Gitea was empty.",
        "Bearer authentication failed",
        "used 1200 input tokens",
        "https://gitea.local/org/api/pulls/12",
        "GET /console/?status=waiting&agent=help-bot",  # other query parameters stay
        "carol@example.com asked in ~team-eng-platform",  # emails stay (D13)
    ],
)
def test_ordinary_text_is_left_alone(text: str) -> None:
    assert Redactor(KEY).redact_text(text) == text


def test_sensitive_field_names_mask_the_whole_value() -> None:
    data = {
        "user": "carol",
        "password": "hunter2",  # short and formatless: only the name gives it away
        "X-Redmine-API-Key": "0123456789abcdef",
        "headers": {"Authorization": "whatever", "Accept": "application/json"},
        "session_cookie": "abc",
        "credentials": {"user": "x", "pin": 1234},
        "usage": {"input_tokens": 1200, "max_tokens": 4096},
    }
    out = Redactor(KEY).redact(data)
    assert out["user"] == "carol"
    assert out["password"].startswith("[REDACTED:password:")
    assert out["X-Redmine-API-Key"].startswith("[REDACTED:api_key:")
    assert out["headers"]["Authorization"].startswith("[REDACTED:auth:")
    assert out["headers"]["Accept"] == "application/json"
    assert out["session_cookie"].startswith("[REDACTED:cookie:")
    assert all(v.startswith("[REDACTED:secret:") for v in out["credentials"].values())
    assert out["usage"] == data["usage"]


@pytest.mark.parametrize(
    ("key", "kept"),
    [
        ("session.id", True),  # OpenInference's: a thread's ID, Phoenix groups by it
        ("session_id", False),  # a web session's cookie
        ("sessionId", False),
        ("Session.ID", False),  # only the exact OpenInference key is let through
        ("mcp.session.id", False),  # an MCP server's own session
        ("http.session.id", False),
    ],
)
def test_only_openinferences_session_id_is_kept_by_name(key: str, kept: bool) -> None:
    out = Redactor(KEY).redact_attribute(key, "q8rjz3k1ifbu7m6tnc5ex4wo9h")
    assert (out == "q8rjz3k1ifbu7m6tnc5ex4wo9h") is kept
    if not kept:
        assert out.startswith("[REDACTED:cookie:")


def test_a_kept_session_id_is_kept_only_as_a_span_attribute() -> None:
    r = Redactor(KEY)
    r.register("plain-looking-thread-secret-0042", "secret")
    # Its value still goes through the value detectors.
    assert r.redact_attribute("session.id", ANTHROPIC).startswith("[REDACTED:api_key:")
    out = r.redact_attribute("session.id", "plain-looking-thread-secret-0042")
    assert out.startswith("[REDACTED:secret:")
    # The same name inside a value, such as a tool result's JSON or a log entry, is masked.
    nested = r.redact_attribute("tool.result", '{"session.id": "q8rjz3k1ifbu7m6tnc5ex4wo9h"}')
    assert "q8rjz3k1ifbu7m6tnc5ex4wo9h" not in nested
    assert r.redact({"session.id": "q8rjz3k1ifbu7m6tnc5ex4wo9h"})["session.id"].startswith(
        "[REDACTED:cookie:"
    )


def test_registered_values_are_masked_anywhere() -> None:
    r = Redactor(KEY)
    r.register("plain-looking-redmine-key-0042", "api_key")
    r.register("short")  # too short to register: would hit ordinary text
    out = r.redact({"note": "called with plain-looking-redmine-key-0042 as admin", "x": "short"})
    assert "plain-looking-redmine-key-0042" not in json.dumps(out)
    assert "[REDACTED:api_key:" in out["note"]
    assert out["x"] == "short"


def test_json_inside_a_string_is_parsed() -> None:
    # Span attributes carry tool arguments and messages as JSON strings.
    attr = json.dumps({"tool": "redmine.create_issue", "args": {"api_key": "abc", "title": "x"}})
    out = json.loads(Redactor(KEY).redact_string(attr))
    assert out["args"]["api_key"].startswith("[REDACTED:api_key:")
    assert out["args"]["title"] == "x"


def test_the_marker_hash_is_stable_per_key_and_hides_the_value() -> None:
    a, b = Redactor(KEY), Redactor(b"other-key" * 4)
    m1 = a.redact_text(f"x {ANTHROPIC}")
    assert m1 == a.redact_text(f"x {ANTHROPIC}")  # same value, same marker: traceable
    assert m1 != a.redact_text(f"x {ANTHROPIC[:-1]}B")  # different value, different marker
    assert m1 != b.redact_text(f"x {ANTHROPIC}")  # keyed: can't be checked without the key
