"""Who a run acts for (H8, M8). MS1 has only the principal; team lookup comes in MS2 (H4)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    """The requester, the agent and its owning team. A scheduled run has no requester."""

    requester: str | None
    agent: str
    team: str


__all__ = ["Principal"]
