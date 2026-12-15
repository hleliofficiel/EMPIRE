"""Human-in-the-loop approval inbox.

Agents request approval for risky actions; the owner approves or rejects.
Nothing risky executes until approved.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ApprovalRequest, TaskRecord
from . import audit


def _ref() -> str:
    return "APR-" + uuid.uuid4().hex[:8].upper()


def request(
    db: Session,
    *,
    action: str,
    requested_by: str,
    payload: dict | None = None,
    reason: str = "",
    task_id: int | None = None,
) -> ApprovalRequest:
    apr = ApprovalRequest(
        reference=_ref(),
        action=action[:120],
        requested_by=requested_by,
        payload=__import__("json").dumps(payload or {}, ensure_ascii=False, default=str),
        reason=reason[:4000],
        task_id=task_id,
        status="pending",
    )
    db.add(apr)
    db.flush()
    audit.record(db, actor=requested_by, action="approval.requested", entity="approval", entity_id=apr.id, data={"action": action, "reference": apr.reference})
    return apr


def decide(db: Session, *, reference: str, approved: bool, decided_by: str, note: str = "") -> ApprovalRequest | None:
    apr = db.execute(select(ApprovalRequest).where(ApprovalRequest.reference == reference)).scalar_one_or_none()
    if apr is None:
        return None
    apr.status = "approved" if approved else "rejected"
    apr.decided_by = decided_by
    apr.decision_note = note[:4000]
    apr.decided_at = datetime.now(timezone.utc)
    db.flush()
    audit.record(db, actor=decided_by, action=f"approval.{apr.status}", entity="approval", entity_id=apr.id, data={"reference": reference, "note": note[:200]})
    return apr


def pending(db: Session, limit: int = 50) -> list[ApprovalRequest]:
    return list(db.execute(select(ApprovalRequest).where(ApprovalRequest.status == "pending").order_by(ApprovalRequest.id.desc()).limit(limit)).scalars())


def all_requests(db: Session, limit: int = 100) -> list[ApprovalRequest]:
    return list(db.execute(select(ApprovalRequest).order_by(ApprovalRequest.id.desc()).limit(limit)).scalars())


def get(db: Session, reference: str) -> ApprovalRequest | None:
    return db.execute(select(ApprovalRequest).where(ApprovalRequest.reference == reference)).scalar_one_or_none()


def is_approved(db: Session, reference: str) -> bool:
    apr = get(db, reference)
    return apr is not None and apr.status == "approved"
