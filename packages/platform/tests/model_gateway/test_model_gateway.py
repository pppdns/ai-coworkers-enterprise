"""The route switch (D20): which upstream a model list entry reaches, and what a missing key says."""

import pytest
from pydantic_ai.models.anthropic import AnthropicModel

from coworkers_platform.model_gateway import ModelGateway, ModelGatewayError, Route
from coworkers_platform.settings import load_settings

MODELS = {"default": "claude-opus-5-5", "fast": "claude-haiku-5-5"}


@pytest.mark.parametrize(
    ("route", "entry", "model_name", "base_url"),
    [
        ("vercel", "default", "anthropic/claude-opus-5.5", "https://ai-gateway.vercel.sh"),
        ("vercel", "fast", "anthropic/claude-haiku-5.5", "https://ai-gateway.vercel.sh"),
        ("anthropic", "default", "claude-opus-5-5", "https://api.anthropic.com"),
    ],
)
def test_each_route_reaches_its_upstream(
    route: Route, entry: str, model_name: str, base_url: str
) -> None:
    model = ModelGateway.for_route(MODELS, route, "test-key").resolve(entry)
    assert isinstance(model, AnthropicModel)
    assert model.model_name == model_name
    assert model.base_url.rstrip("/") == base_url


@pytest.mark.parametrize(
    ("route", "hint"),
    [("vercel", "AI_GATEWAY_API_KEY"), ("anthropic", "COWORKERS_ANTHROPIC_API_KEY")],
)
def test_a_missing_key_fails_with_what_to_set(route: Route, hint: str) -> None:
    with pytest.raises(ModelGatewayError, match=hint):
        ModelGateway.for_route(MODELS, route, None).resolve("default")


def test_an_unknown_entry_is_refused() -> None:
    with pytest.raises(ModelGatewayError, match="no model list entry 'big'"):
        ModelGateway.for_route(MODELS, "vercel", "test-key").resolve("big")


def test_the_key_follows_the_route_and_empty_means_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COWORKERS_DATABASE_URL", "postgresql://app@db/app")
    monkeypatch.delenv("COWORKERS_LLM_ROUTE", raising=False)  # a developer's machine may set it
    monkeypatch.setenv("COWORKERS_AI_GATEWAY_API_KEY", "vercel-key-1")
    monkeypatch.setenv("COWORKERS_ANTHROPIC_API_KEY", "")  # what Compose passes when it's unset
    assert load_settings().llm_api_key() == "vercel-key-1"
    monkeypatch.setenv("COWORKERS_LLM_ROUTE", "anthropic")
    s = load_settings()
    assert s.anthropic_api_key is None
    assert s.llm_api_key() is None
    assert "vercel-key-1" in {v for v, _ in s.secret_values()}
