"""Owner assistance requests.

Agents investigate first. If a human action is unavoidable (identity checks,
CAPTCHA, legal terms, payment accounts) they create a structured request. The
task that needs the resource waits in the queue and resumes after approval.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import OwnerRequest, TaskRecord
from . import audit, notifications, tasks
from .notifications import Sender


def _reference() -> str:
    return f"REQ-{uuid.uuid4().hex[:8].upper()}"


def render(request: OwnerRequest) -> str:
    try:
        alternatives = json.loads(request.alternatives)
    except json.JSONDecodeError:
        alternatives = []
    alt_text = "\n".join(f"- {a}" for a in alternatives) or "- none found"
    return (
        "NEW OWNER REQUEST\n\n"
        f"Reference: {request.reference}\n"
        f"Service: {request.service}\n"
        f"Requested by: {request.requested_by}\n\n"
        f"Reason:\n{request.reason}\n\n"
        f"Required action:\n{request.required_action}\n\n"
        f"Alternatives checked:\n{alt_text}\n\n"
        f"Estimated cost: {request.estimated_cost_cents / 100:.2f} USD\n"
        f"Expected benefit:\n{request.expected_benefit}\n\n"
        "Status: Waiting for owner action.\n"
        f"Reply: /owner_approve {request.reference}  or  /owner_reject {request.reference}"
    )


def create(
    db: Session,
    *,
    service: str,
    requested_by: str,
    reason: str,
    required_action: str,
    expected_benefit: str,
    alternatives: list[str] | None = None,
    estimated_cost_cents: int = 0,
    task_id: int | None = None,
    sender: Sender | None = None,
) -> OwnerRequest:
    request = OwnerRequest(
        reference=_reference(),
        service=service[:120],
        requested_by=requested_by,
        reason=reason,
        required_action=required_action,
        expected_benefit=expected_benefit,
        alternatives=json.dumps(alternatives or []),
        estimated_cost_cents=estimated_cost_cents,
        task_id=task_id,
        status="pending",
    )
    db.add(request)
    db.flush()
    audit.record(
        db,
        actor=requested_by,
        action="owner_request.created",
        entity="owner_request",
        entity_id=request.id,
        data={"service": service, "reference": request.reference, "task_id": task_id},
    )
    notifications.notify(db, render(request), sender)
    return request


def get(db: Session, reference: str) -> OwnerRequest | None:
    return db.execute(select(OwnerRequest).where(OwnerRequest.reference == reference)).scalar_one_or_none()


def pending(db: Session) -> list[OwnerRequest]:
    return list(
        db.execute(
            select(OwnerRequest).where(OwnerRequest.status == "pending").order_by(OwnerRequest.id.asc())
        ).scalars()
    )


def resolve(db: Session, reference: str, *, approve: bool, note: str = "", sender: Sender | None = None) -> OwnerRequest:
    request = get(db, reference)
    if request is None:
        raise ValueError("request not found")
    if request.status != "pending":
        raise ValueError(f"request is already {request.status}")
    request.status = "completed" if approve else "rejected"
    request.owner_note = note
    request.resolved_at = datetime.now(timezone.utc)

    resumed = None
    if approve and request.task_id:
        task = db.get(TaskRecord, request.task_id)
        if task is not None and task.status in ("blocked", "queued", "failed"):
            task.status = "queued"
            task.finished_at = None
            task.error = ""
            resumed = task
            tasks.emit(
                db,
                sender="owner",
                recipient=task.created_by,
                content=f"Owner approved {request.reference}. Task #{task.id} resumed.",
                kind="owner_resolution",
                task_id=task.id,
            )

    audit.record(
        db,
        actor="owner",
        action="owner_request.resolved",
        entity="owner_request",
        entity_id=request.id,
        data={"approve": approve, "reference": reference, "resumed_task": resumed.id if resumed else None},
    )
    notifications.notify(
        db,
        f"Owner request {request.reference} ({request.service}) is {request.status}."
        + (f"\nTask #{resumed.id} resumed." if resumed else ""),
        sender,
    )
    db.flush()
    return request


def block_task(db: Session, task: TaskRecord, reason: str) -> TaskRecord:
    """Park a task until the owner resolves a request."""
    task.status = "blocked"
    task.error = reason[:1000]
    tasks.emit(db, sender="system", recipient=task.created_by, content=reason, kind="blocked", task_id=task.id)
    db.flush()
    return task
