"""Task verification: completion must be backed by evidence.

A task is not complete because an agent says so. Verification records
evidence (files, tests, API responses, deployments, db rows) and marks the
task verified or failed.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import TaskRecord, TaskVerification


def add_evidence(db: Session, *, task_id: int, kind: str, evidence: dict, verified_by: str = "") -> TaskVerification:
    v = TaskVerification(task_id=task_id, kind=kind, evidence=json.dumps(evidence, ensure_ascii=False, default=str), verified=False)
    db.add(v)
    db.flush()
    return v


def verify(db: Session, *, task_id: int, verified_by: str = "owner", note: str = "") -> TaskVerification | None:
    v = db.execute(select(TaskVerification).where(TaskVerification.task_id == task_id).order_by(TaskVerification.id.desc())).scalar_one_or_none()
    if v is None:
        v = TaskVerification(task_id=task_id, kind="manual", evidence="{}", verified=True, verified_by=verified_by, note=note)
        db.add(v)
    else:
        v.verified = True
        v.verified_by = verified_by
        v.note = note
        v.verified_at = datetime.now(timezone.utc)
    db.flush()
    # mark task verified in result if present
    task = db.get(TaskRecord, task_id)
    if task is not None and task.result:
        try:
            data = json.loads(task.result)
        except json.JSONDecodeError:
            data = {}
        data["verified"] = True
        data["verified_by"] = verified_by
        task.result = json.dumps(data, ensure_ascii=False, default=str)
        db.flush()
    return v


def fail_verification(db: Session, *, task_id: int, reason: str, verified_by: str = "system") -> TaskVerification | None:
    v = db.execute(select(TaskVerification).where(TaskVerification.task_id == task_id).order_by(TaskVerification.id.desc())).scalar_one_or_none()
    if v is None:
        v = TaskVerification(task_id=task_id, kind="manual", evidence="{}", verified=False, verified_by=verified_by, note=reason)
        db.add(v)
    else:
        v.verified = False
        v.note = reason
        v.verified_by = verified_by
    db.flush()
    return v


def status(db: Session, task_id: int) -> dict:
    rows = list(db.execute(select(TaskVerification).where(TaskVerification.task_id == task_id)).scalars())
    return {
        "task_id": task_id,
        "has_evidence": bool(rows),
        "verified": any(r.verified for r in rows),
        "items": [{"id": r.id, "kind": r.kind, "verified": r.verified, "note": r.note} for r in rows],
    }
