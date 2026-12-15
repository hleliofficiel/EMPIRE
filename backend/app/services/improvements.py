"""Self-improvement: find repeated failures, propose fixes, apply safely, roll back.

Only a small allow-list of operational settings can change automatically.
Security, finance and owner-privilege settings are always blocked.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Improvement, TaskRecord
from . import audit

# Changing these would alter controls and requires the owner.
FORBIDDEN_KEYS = {
    "secret_key",
    "auto_spend_enabled",
    "auto_spend_limit_cents",
    "min_reserve_cents",
    "opening_balance_cents",
    "tax_rate_pct",
    "profit_owner_pct",
    "profit_reserve_pct",
    "profit_reinvest_pct",
    "profit_innovation_pct",
    "owner_telegram_id",
    "owner_password",
}

ALLOWED_KEYS = {
    "max_task_attempts",
    "circuit_breaker_threshold",
    "circuit_breaker_cooldown_seconds",
    "max_tasks_per_cycle",
    "research_max_sources",
    "ai_max_cost_per_task_usd",
    "daily_loop_hour_utc",
}


def propose(
    db: Session,
    *,
    title: str,
    area: str,
    problem: str,
    proposal: str,
    expected_benefit: str,
    actor: str = "ceo",
) -> Improvement:
    existing = db.execute(
        select(Improvement).where(Improvement.title == title, Improvement.status.in_(("proposed", "applied")))
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    improvement = Improvement(
        title=title[:240],
        area=area,
        problem=problem,
        proposal=proposal,
        expected_benefit=expected_benefit,
        status="proposed",
    )
    db.add(improvement)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="improvement.proposed",
        entity="improvement",
        entity_id=improvement.id,
        data={"title": title, "area": area},
    )
    return improvement


def detect_from_failures(db: Session, *, threshold: int = 2) -> list[Improvement]:
    rows = db.execute(
        select(TaskRecord.kind, func.count(TaskRecord.id))
        .where(TaskRecord.status == "failed")
        .group_by(TaskRecord.kind)
    ).all()
    created = []
    for kind, count in rows:
        if count < threshold:
            continue
        title = f"Reduce repeated failures in '{kind}' tasks"
        improvement = propose(
            db,
            title=title,
            area=kind,
            problem=f"{count} tasks of kind '{kind}' failed permanently.",
            proposal=(
                "Review the failing step, add a validation checkpoint before the task is marked done, "
                "and raise the retry budget only for this task kind."
            ),
            expected_benefit="Fewer lost tasks and less wasted AI spend.",
        )
        created.append(improvement)
    if created:
        db.flush()
    return created


def apply(db: Session, improvement_id: int, *, settings_key: str = "", new_value: str = "", actor: str = "system") -> Improvement:
    improvement = db.get(Improvement, improvement_id)
    if improvement is None:
        raise ValueError("improvement not found")
    if improvement.status != "proposed":
        raise ValueError(f"improvement is {improvement.status}")

    if settings_key:
        if settings_key in FORBIDDEN_KEYS or settings_key not in ALLOWED_KEYS:
            audit.record(
                db,
                actor=actor,
                action="improvement.blocked",
                entity="improvement",
                entity_id=improvement.id,
                data={"key": settings_key, "reason": "protected setting"},
            )
            raise PermissionError(f"setting '{settings_key}' cannot be changed automatically")
        from ..config import get_settings

        current = str(getattr(get_settings(), settings_key, ""))
        improvement.applied_change = json.dumps({"key": settings_key, "old": current, "new": new_value})
    else:
        improvement.applied_change = json.dumps({"key": "", "old": "", "new": ""})

    improvement.status = "applied"
    improvement.applied_at = datetime.now(timezone.utc)
    improvement.metric_before = json.dumps(_metrics(db))
    audit.record(
        db,
        actor=actor,
        action="improvement.applied",
        entity="improvement",
        entity_id=improvement.id,
        data=json.loads(improvement.applied_change),
    )
    db.flush()
    return improvement


def rollback(db: Session, improvement_id: int, actor: str = "owner") -> Improvement:
    improvement = db.get(Improvement, improvement_id)
    if improvement is None:
        raise ValueError("improvement not found")
    if improvement.status != "applied":
        raise ValueError("only applied improvements can be rolled back")
    change = json.loads(improvement.applied_change or "{}")
    improvement.status = "rolled_back"
    improvement.rolled_back_at = datetime.now(timezone.utc)
    improvement.metric_after = json.dumps(_metrics(db))
    audit.record(
        db,
        actor=actor,
        action="improvement.rolled_back",
        entity="improvement",
        entity_id=improvement.id,
        data=change,
    )
    db.flush()
    return improvement


def _metrics(db: Session) -> dict:
    total = db.execute(select(func.count(TaskRecord.id))).scalar_one() or 0
    failed = (
        db.execute(select(func.count(TaskRecord.id)).where(TaskRecord.status == "failed")).scalar_one() or 0
    )
    return {"tasks_total": int(total), "tasks_failed": int(failed)}
