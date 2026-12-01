"""Every model call goes through here (M28): a spec names an entry of the model list, never a
provider. Upstream, calls go to Vercel AI Gateway's Anthropic Messages endpoint, or straight
to Anthropic through the per-machine switch (D20). Tests supply the model (``FunctionModel``,
M37) through ``build``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Literal

from anthropic import AsyncAnthropic
from genai_prices import calc_price
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.settings import ModelSettings

Route = Literal["vercel", "anthropic"]
VERCEL_BASE_URL = "https://ai-gateway.vercel.sh"

# Per-block cache breakpoints: the instructions, the tool definitions and the last message.
# Both routes accept them; Anthropic's top-level automatic caching may not pass a gateway.
CACHING = AnthropicModelSettings(
    anthropic_cache_instructions=True,
    anthropic_cache_tool_definitions=True,
    anthropic_cache_messages=True,
)


class ModelGatewayError(Exception):
    pass


def vercel_model_id(model_id: str) -> str:
    """Anthropic's ID → Vercel's: ``claude-opus-5-5`` → ``anthropic/claude-opus-5.5``."""
    return "anthropic/" + re.sub(r"-(\d+)-(\d+)$", r"-\1.\2", model_id)


class _VercelModel(AnthropicModel):
    """Prices each response under Anthropic's model ID. Vercel answers with its own name
    (``anthropic/claude-opus-5.5``), which genai-prices doesn't know, so without this the run
    has no cost and the cost limit can't apply (M17). Vercel adds no markup (D20)."""

    def __init__(self, model_id: str, **kwargs: object) -> None:
        super().__init__(vercel_model_id(model_id), **kwargs)  # ty: ignore[invalid-argument-type]
        self._anthropic_id = model_id

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        response = await super().request(messages, model_settings, model_request_parameters)
        if response.usage.cost is None:
            try:
                price = calc_price(response.usage, self._anthropic_id, provider_id="anthropic")
            except LookupError, ValueError:
                return response  # unpriced, as Pydantic AI leaves it
            response.usage.cost = price.total_price
        return response


def anthropic_builder(route: Route, api_key: str | None) -> Callable[[str], Model] | None:
    """What turns a model list ID into a model on ``route``; ``None`` without a key."""
    if not api_key:
        return None
    base_url = VERCEL_BASE_URL if route == "vercel" else None
    provider = AnthropicProvider(
        anthropic_client=AsyncAnthropic(api_key=api_key, base_url=base_url)
    )
    cls = _VercelModel if route == "vercel" else AnthropicModel

    def build(model_id: str) -> Model:
        return cls(model_id, provider=provider, settings=CACHING)

    return build


MISSING_KEY = {
    "vercel": "set COWORKERS_AI_GATEWAY_API_KEY (in development, AI_GATEWAY_API_KEY in the root .env)",
    "anthropic": "set COWORKERS_ANTHROPIC_API_KEY, or COWORKERS_LLM_ROUTE=vercel with a Vercel key",
}


class ModelGateway:
    def __init__(
        self,
        model_list: Mapping[str, str],
        build: Callable[[str], Model] | None = None,
        *,
        missing: str = "no model provider is configured",
    ) -> None:
        """``model_list`` maps entry names to model IDs; ``build`` turns an ID into a model.
        ``missing`` says what to do when there's no ``build``."""
        self._list = dict(model_list)
        self._build = build
        self._missing = missing

    @classmethod
    def for_route(
        cls, model_list: Mapping[str, str], route: Route, api_key: str | None
    ) -> ModelGateway:
        build = anthropic_builder(route, api_key)
        return cls(model_list, build, missing=f"no model provider: {MISSING_KEY[route]}")

    def resolve(self, name: str) -> Model:
        model_id = self._list.get(name)
        if model_id is None:
            raise ModelGatewayError(f"no model list entry {name!r} (entries: {sorted(self._list)})")
        if self._build is None:
            raise ModelGatewayError(self._missing)
        return self._build(model_id)


__all__ = ["CACHING", "ModelGateway", "ModelGatewayError", "Route", "vercel_model_id"]
