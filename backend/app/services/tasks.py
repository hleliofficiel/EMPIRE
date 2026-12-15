"""Task queue, retries, circuit breakers and agent-to-agent delegation.

The queue lives in the database so work survives restarts. Duplicate
deduplication keys stop agents from repeating the same task forever.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import AgentMessage, AgentRecord, TaskRecord
from . import audit

ACTIVE_STATUSES = ("queued", "running")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def ensure_agent(
    db: Session,
    *,
    slug: str,
    name: str,
    title: str = "",
    mission: str = "",
    permissions: list[str] | None = None,
) -> AgentRecord:
    agent = db.execute(select(AgentRecord).where(AgentRecord.slug == slug)).scalar_one_or_none()
    if agent is None:
        agent = AgentRecord(
            slug=slug,
            name=name,
            title=title,
            mission=mission,
            permissions=json.dumps(permissions or []),
            status="active",
        )
        db.add(agent)
        db.flush()
        audit.record(db, actor="system", action="agent.created", entity="agent", entity_id=agent.id, data={"slug": slug})
    return agent


def agent_permissions(db: Session, slug: str) -> list[str]:
    agent = db.execute(select(AgentRecord).where(AgentRecord.slug == slug)).scalar_one_or_none()
    if agent is None:
        return []
    try:
        return list(json.loads(agent.permissions))
    except json.JSONDecodeError:
        return []


def has_permission(db: Session, slug: str, permission: str) -> bool:
    permissions = agent_permissions(db, slug)
    return "admin" in permissions or permission in permissions


def find_task(db: Session, task_id: int) -> TaskRecord | None:
    return db.get(TaskRecord, task_id)


def enqueue(
    db: Session,
    *,
    title: str,
    assigned_to: str,
    kind: str = "general",
    description: str = "",
    created_by: str = "system",
    priority: int = 5,
    payload: dict | None = None,
    dedupe_key: str | None = None,
    parent_id: int | None = None,
    project_id: int | None = None,
    max_attempts: int | None = None,
) -> TaskRecord:
    settings = get_settings()
    if dedupe_key:
        existing = db.execute(
            select(TaskRecord).where(
                TaskRecord.dedupe_key == dedupe_key, TaskRecord.status.in_(ACTIVE_STATUSES)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
    task = TaskRecord(
        title=title[:240],
        kind=kind,
        description=description,
        assigned_to=assigned_to,
        created_by=created_by,
        priority=priority,
        payload=json.dumps(payload or {}, ensure_ascii=False),
        dedupe_key=dedupe_key,
        parent_id=parent_id,
        project_id=project_id,
        max_attempts=max_attempts or settings.max_task_attempts,
        status="queued",
    )
    db.add(task)
    db.flush()
    audit.record(
        db,
        actor=created_by,
        action="task.enqueued",
        entity="task",
        entity_id=task.id,
        data={"title": task.title, "assigned_to": assigned_to, "kind": kind, "priority": priority},
    )
    return task


def claim_next(db: Session, agent_slug: str, settings: Settings | None = None) -> TaskRecord | None:
    settings = settings or get_settings()
    agent = db.execute(select(AgentRecord).where(AgentRecord.slug == agent_slug)).scalar_one_or_none()
    if agent is not None:
        open_until = _aware(agent.circuit_open_until)
        if open_until and open_until > _now():
            return None
        if agent.status not in ("active", "idle"):
            return None
    task = db.execute(
        select(TaskRecord)
        .where(TaskRecord.assigned_to == agent_slug, TaskRecord.status == "queued")
        .order_by(TaskRecord.priority.asc(), TaskRecord.id.asc())
        .limit(1)
    ).scalar_one_or_none()
    if task is None:
        return None
    task.status = "running"
    task.attempts += 1
    task.started_at = _now()
    if agent is not None:
        agent.last_heartbeat = _now()
    db.flush()
    return task


def complete(db: Session, task: TaskRecord, result: dict | None = None, actor: str = "system") -> TaskRecord:
    task.status = "done"
    task.result = json.dumps(result or {}, ensure_ascii=False, default=str)
    task.error = ""
    task.finished_at = _now()
    agent = db.execute(select(AgentRecord).where(AgentRecord.slug == task.assigned_to)).scalar_one_or_none()
    if agent is not None:
        agent.tasks_completed += 1
        agent.consecutive_failures = 0
        agent.circuit_open_until = None
        total = agent.tasks_completed + agent.tasks_failed
        agent.performance_score = round(agent.tasks_completed / total, 3) if total else 0.0
    audit.record(
        db,
        actor=actor,
        action="task.completed",
        entity="task",
        entity_id=task.id,
        data={"assigned_to": task.assigned_to, "title": task.title},
    )
    db.flush()
    return task


def fail(
    db: Session,
    task: TaskRecord,
    error: str,
    settings: Settings | None = None,
    actor: str = "system",
) -> TaskRecord:
    settings = settings or get_settings()
    task.error = error[:2000]
    agent = db.execute(select(AgentRecord).where(AgentRecord.slug == task.assigned_to)).scalar_one_or_none()
    if agent is not None:
        agent.consecutive_failures += 1
        if agent.consecutive_failures >= settings.circuit_breaker_threshold:
            agent.circuit_open_until = _now() + timedelta(seconds=settings.circuit_breaker_cooldown_seconds)
            agent.status = "paused"
            audit.record(
                db,
                actor="system",
                action="agent.circuit_open",
                entity="agent",
                entity_id=agent.id,
                data={"slug": agent.slug, "failures": agent.consecutive_failures},
            )

    if task.attempts < task.max_attempts:
        task.status = "queued"
        task.finished_at = None
        audit.record(
            db,
            actor=actor,
            action="task.retry_scheduled",
            entity="task",
            entity_id=task.id,
            data={"attempt": task.attempts, "max_attempts": task.max_attempts, "error": error[:300]},
        )
    else:
        task.status = "failed"
        task.finished_at = _now()
        if agent is not None:
            agent.tasks_failed += 1
            total = agent.tasks_completed + agent.tasks_failed
            agent.performance_score = round(agent.tasks_completed / total, 3) if total else 0.0
        audit.record(
            db,
            actor=actor,
            action="task.failed",
            entity="task",
            entity_id=task.id,
            data={"error": error[:300]},
        )
    db.flush()
    return task


def emit(
    db: Session,
    sender: str,
    recipient: str,
    content: str,
    kind: str = "note",
    task_id: int | None = None,
) -> AgentMessage:
    message = AgentMessage(
        sender=sender, recipient=recipient, kind=kind, content=content[:8000], task_id=task_id
    )
    db.add(message)
    db.flush()
    return message


def delegate(
    db: Session,
    *,
    sender: str,
    recipient: str,
    title: str,
    kind: str = "general",
    description: str = "",
    priority: int = 5,
    payload: dict | None = None,
    dedupe_key: str | None = None,
    parent_id: int | None = None,
    project_id: int | None = None,
) -> TaskRecord:
    """Create a task for another agent and log the hand-off message."""
    task = enqueue(
        db,
        title=title,
        assigned_to=recipient,
        kind=kind,
        description=description,
        created_by=sender,
        priority=priority,
        payload=payload,
        dedupe_key=dedupe_key,
        parent_id=parent_id,
        project_id=project_id,
    )
    emit(
        db,
        sender=sender,
        recipient=recipient,
        content=f"Task #{task.id}: {title}",
        kind="delegation",
        task_id=task.id,
    )
    return task


def open_tasks(db: Session, limit: int = 50) -> list[TaskRecord]:
    return list(
        db.execute(
            select(TaskRecord)
            .where(TaskRecord.status.in_(ACTIVE_STATUSES))
            .order_by(TaskRecord.priority.asc(), TaskRecord.id.asc())
            .limit(limit)
        ).scalars()
    )


def agent_workload(db: Session) -> dict[str, int]:
    rows = db.execute(
        select(TaskRecord.assigned_to, TaskRecord.status).where(TaskRecord.status.in_(ACTIVE_STATUSES))
    ).all()
    workload: dict[str, int] = {}
    for slug, _status in rows:
        workload[slug] = workload.get(slug, 0) + 1
    return workload
