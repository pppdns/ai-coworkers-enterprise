"""Approval buttons nobody can forge (M10, S13): what a button stands for, signed with a key in
the secrets store, so a forged or altered click is refused. Any chat connector can carry the
signed context in its buttons and verify it when the click comes back."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Action:
    """What an approval button stands for (M10); signed, so a forged call is refused."""

    bot: str
    run_id: uuid.UUID
    tool_call_id: str
    approved: bool


def _mac(key: str, action: Action) -> str:
    plain = json.dumps(
        [action.bot, str(action.run_id), action.tool_call_id, action.approved],
        separators=(",", ":"),
    )
    return hmac.new(bytes.fromhex(key), plain.encode(), hashlib.sha256).hexdigest()


def sign_action(key: str, action: Action) -> dict[str, Any]:
    """The button's context, which the chat tool keeps and sends back on a click."""
    return {
        "bot": action.bot,
        "run_id": str(action.run_id),
        "tool_call_id": action.tool_call_id,
        "approved": action.approved,
        "sig": _mac(key, action),
    }


def verify_action(key: str, context: Mapping[str, Any]) -> Action | None:
    try:
        action = Action(
            bot=str(context["bot"]),
            run_id=uuid.UUID(str(context["run_id"])),
            tool_call_id=str(context["tool_call_id"]),
            approved=context["approved"] is True,
        )
        sig = str(context["sig"])
    except KeyError, ValueError, TypeError:
        return None
    return action if hmac.compare_digest(sig, _mac(key, action)) else None
