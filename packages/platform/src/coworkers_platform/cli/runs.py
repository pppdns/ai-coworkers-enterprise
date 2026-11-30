"""``coworkers-platform runs show <run> --as <login>``: a run's steps, policy decisions, approvals and
errors from the audit log, as the reader may see them (M39, M13)."""

from __future__ import annotations

import json
import sys
import uuid
from typing import Any

import psycopg

from coworkers_platform.audit import AuditRow
from coworkers_platform.rundata import audit_view
from coworkers_platform.settings import Settings


def _summary(entry: AuditRow) -> str:
    body: dict[str, Any] = entry.body
    if entry.kind == "policy_decision":
        rule = f" rule {body['rule']}" if body.get("rule") else ""
        approved = ", approved" if body.get("approved") else ""
        return f"{body['effect']} ({body['layer']}{rule}; risk {body.get('risk')}{approved})"
    text = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    return text if len(text) <= 160 else text[:157] + "..."


def format_view(entries: list[AuditRow]) -> list[str]:
    lines = []
    for e in entries:
        step = f"step {e.step}" if e.step is not None else ""
        lines.append(
            f"{e.created_at:%Y-%m-%d %H:%M:%S}  {step:<8}{e.kind:<22}{e.tool or '':<24}"
            f"{_summary(e)}".rstrip()
        )
    return lines


async def show(settings: Settings, run_id: uuid.UUID, reader: str) -> int:
    url = settings.database_url.get_secret_value()
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        view = await audit_view(conn, run_id, reader, settings.platform_admins)
    if view is None:
        sys.stderr.write(f"no run {run_id} that {reader} may see\n")
        return 1
    run = view.run
    out = [
        f"run {run.id}: {run.team}/{run.agent} for {run.requester or '(schedule)'}, {run.status}"
        + (f": {run.error.get('reason')}" if run.error else ""),
        f"spec {run.spec_version[:12]}"
        + ("; read as a platform admin (logged)" if view.as_admin else ""),
        *format_view(view.entries),
    ]
    sys.stdout.write("\n".join(out) + "\n")
    return 0
