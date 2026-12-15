"""Execution tracing for agents.

Each task run creates a trace; nested spans record steps, tool calls, AI
calls and memory operations with timing and token/cost data.
"""
from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from ..models import TraceSpan


def _now() -> datetime:
    return datetime.now(timezone.utc)


def new_trace_id() -> str:
    return uuid.uuid4().hex[:16]


def start_span(
    db: Session,
    *,
    trace_id: str,
    name: str,
    kind: str = "step",
    agent_slug: str = "",
    task_id: int | None = None,
    parent_id: int | None = None,
    data: dict | None = None,
) -> TraceSpan:
    span = TraceSpan(
        trace_id=trace_id,
        parent_id=parent_id,
        name=name[:160],
        kind=kind,
        agent_slug=agent_slug,
        task_id=task_id,
        data=json_dumps(data or {}),
    )
    db.add(span)
    db.flush()
    return span


def finish_span(
    db: Session,
    span: TraceSpan,
    *,
    status: str = "ok",
    data: dict | None = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cost_cents: int = 0,
) -> TraceSpan:
    span.status = status
    span.finished_at = _now()
    if data:
        span.data = json_dumps({**json_loads(span.data), **data})
    span.prompt_tokens = prompt_tokens
    span.completion_tokens = completion_tokens
    span.cost_cents = cost_cents
    db.flush()
    return span


def json_dumps(obj: Any) -> str:
    import json

    return json.dumps(obj, ensure_ascii=False, default=str)


def json_loads(raw: str | None) -> dict:
    import json

    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


@contextmanager
def span(db: Session, *, trace_id: str, name: str, kind: str = "step", agent_slug: str = "", task_id: int | None = None, parent_id: int | None = None, data: dict | None = None):
    s = start_span(db, trace_id=trace_id, name=name, kind=kind, agent_slug=agent_slug, task_id=task_id, parent_id=parent_id, data=data)
    try:
        yield s
    except Exception as exc:  # noqa: BLE001
        finish_span(db, s, status="error", data={"error": str(exc)[:500]})
        raise
    else:
        finish_span(db, s, status="ok")


def recent_traces(db: Session, limit: int = 20) -> list[dict]:
    rows = list(db.execute(__import__("sqlalchemy").select(TraceSpan).order_by(TraceSpan.id.desc()).limit(limit * 4)).scalars())
    # group by trace_id
    traces: dict[str, list[TraceSpan]] = {}
    for r in rows:
        traces.setdefault(r.trace_id, []).append(r)
    out = []
    for tid, spans in list(traces.items())[:limit]:
        root = next((s for s in spans if s.parent_id is None), spans[0])
        out.append(
            {
                "trace_id": tid,
                "root": root.name,
                "agent_slug": root.agent_slug,
                "status": "error" if any(s.status == "error" for s in spans) else "ok",
                "span_count": len(spans),
                "cost_cents": sum(s.cost_cents for s in spans),
                "started_at": root.started_at.isoformat() if root.started_at else None,
            }
        )
    return out
