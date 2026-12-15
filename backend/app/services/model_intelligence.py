"""Model intelligence: registry of models, benchmark scores, selection by task."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AiUsage


# Default routing policy: task kind -> preferred models (ordered).
ROUTING: dict[str, list[str]] = {
    "coding": ["gpt-4o", "claude-3-5-sonnet-20241022", "gpt-4o-mini"],
    "research": ["gpt-4o-mini", "gemini-1.5-flash"],
    "planning": ["gpt-4o", "claude-3-5-sonnet-20241022"],
    "evaluation": ["gpt-4o-mini", "gemini-1.5-flash"],
    "routine": ["gpt-4o-mini", "gemini-1.5-flash"],
    "specialist": ["gpt-4o-mini"],
}


def preferred_models(task_kind: str) -> list[str]:
    return ROUTING.get(task_kind, ["gpt-4o-mini"])


def cost_summary(db: Session, days: int = 30) -> list[dict]:
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import func

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.execute(
        select(AiUsage.model, func.count(AiUsage.id), func.coalesce(func.sum(AiUsage.cost_cents), 0), func.coalesce(func.avg(AiUsage.success.cast(__import__("sqlalchemy").Integer) if False else 1), 0))
    ).all()
    # simpler aggregation
    agg = {}
    for u in db.execute(select(AiUsage).where(AiUsage.created_at >= cutoff)).scalars():
        a = agg.setdefault(u.model, {"model": u.model, "calls": 0, "cost_cents": 0, "success": 0})
        a["calls"] += 1
        a["cost_cents"] += u.cost_cents
        if u.success:
            a["success"] += 1
    out = []
    for m, v in agg.items():
        v["success_rate"] = round(v["success"] / max(v["calls"], 1), 3)
        out.append(v)
    return sorted(out, key=lambda x: x["cost_cents"], reverse=True)


def routing_table() -> dict[str, list[str]]:
    return dict(ROUTING)
