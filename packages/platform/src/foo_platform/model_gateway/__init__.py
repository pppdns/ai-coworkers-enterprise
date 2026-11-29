"""Every model call goes through here (M28): a spec names an entry of the model list, never a
provider. MS1 has no provider: tests supply the model (``FunctionModel``, M37). The real
provider, through Vercel AI Gateway or Anthropic directly, arrives in MS3 (D20)."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from pydantic_ai.models import Model


class ModelGatewayError(Exception):
    pass


class ModelGateway:
    def __init__(
        self, model_list: Mapping[str, str], build: Callable[[str], Model] | None = None
    ) -> None:
        """``model_list`` maps entry names to model IDs; ``build`` turns an ID into a model."""
        self._list = dict(model_list)
        self._build = build

    def resolve(self, name: str) -> Model:
        model_id = self._list.get(name)
        if model_id is None:
            raise ModelGatewayError(f"no model list entry {name!r} (entries: {sorted(self._list)})")
        if self._build is None:
            raise ModelGatewayError("no model provider is configured yet (it arrives in MS3)")
        return self._build(model_id)


__all__ = ["ModelGateway", "ModelGatewayError"]
