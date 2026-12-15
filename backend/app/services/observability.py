"""Operational observability: aggregate metrics across agents and tasks."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import AgentRecord, AiUsage, TaskRecord, ToolInvocation, TraceSpan


def _since(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


def agent_metrics(db: Session, days: int = 30) -> list[dict]:
    cutoff = _since(days)
    out = []
    for a in db.execute(select(AgentRecord)).scalars():
        tasks_done = db.execute(select(func.count(TaskRecord.id)).where(TaskRecord.assigned_to == a.slug, TaskRecord.status == "done", TaskRecord.finished_at >= cutoff)).scalar_one()
        tasks_failed = db.execute(select(func.count(TaskRecord.id)).where(TaskRecord.assigned_to == a.slug, TaskRecord.status == "failed", TaskRecord.finished_at >= cutoff)).scalar_one()
        ai_cost = db.execute(select(func.coalesce(func.sum(AiUsage.cost_cents), 0)).where(AiUsage.agent_slug == a.slug, AiUsage.created_at >= cutoff)).scalar_one()
        tool_fail = db.execute(select(func.count(ToolInvocation.id)).where(ToolInvocation.agent_slug == a.slug, ToolInvocation.ok.is_(False), ToolInvocation.created_at >= cutoff)).scalar_one()
        out.append({
            "slug": a.slug,
            "name": a.name,
            "status": a.status,
            "tasks_completed": int(tasks_done),
            "tasks_failed": int(tasks_failed),
            "success_rate": round(tasks_done / max(tasks_done + tasks_failed, 1), 3),
            "performance_score": a.performance_score,
            "ai_cost_cents": int(ai_cost),
            "tool_failures": int(tool_fail),
            "circuit_open": a.circuit_open_until is not None,
        })
    return out


def system_metrics(db: Session, days: int = 30) -> dict:
    cutoff = _since(days)
    total_tasks = db.execute(select(func.count(TaskRecord.id)).where(TaskRecord.created_at >= cutoff)).scalar_one()
    done = db.execute(select(func.count(TaskRecord.id)).where(TaskRecord.status == "done", TaskRecord.created_at >= cutoff)).scalar_one()
    failed = db.execute(select(func.count(TaskRecord.id)).where(TaskRecord.status == "failed", TaskRecord.created_at >= cutoff)).scalar_one()
    ai_cost = db.execute(select(func.coalesce(func.sum(AiUsage.cost_cents), 0)).where(AiUsage.created_at >= cutoff)).scalar_one()
    ai_calls = db.execute(select(func.count(AiUsage.id)).where(AiUsage.created_at >= cutoff)).scalar_one()
    tool_calls = db.execute(select(func.count(ToolInvocation.id)).where(ToolInvocation.created_at >= cutoff)).scalar_one()
    trace_cost = db.execute(select(func.coalesce(func.sum(TraceSpan.cost_cents), 0)).where(TraceSpan.started_at >= cutoff)).scalar_one()
    return {
        "window_days": days,
        "tasks_total": int(total_tasks),
        "tasks_done": int(done),
        "tasks_failed": int(failed),
        "success_rate": round(done / max(total_tasks, 1), 3),
        "ai_calls": int(ai_calls),
        "ai_cost_cents": int(ai_cost),
        "tool_calls": int(tool_calls),
        "trace_cost_cents": int(trace_cost),
        "agents_total": db.execute(select(func.count(AgentRecord.id))).scalar_one(),
    }
