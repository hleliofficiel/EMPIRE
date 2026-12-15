"""Append-only audit trail with a SHA-256 hash chain.

Agents have no API to update or delete audit rows. Any change to a past row
breaks verification, which is how tampering is detected.
"""
from __future__ import annotations

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AuditLog


def _digest(prev_hash: str, payload: str) -> str:
    return hashlib.sha256(f"{prev_hash}|{payload}".encode()).hexdigest()


def record(
    db: Session,
    actor: str,
    action: str,
    entity: str = "",
    entity_id: str | int = "",
    data: dict | None = None,
) -> AuditLog:
    last = db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(1)).scalar_one_or_none()
    prev_hash = last.hash if last else "genesis"
    body = {
        "actor": actor,
        "action": action,
        "entity": entity,
        "entity_id": str(entity_id),
        "data": data or {},
    }
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False)
    entry = AuditLog(
        actor=actor,
        action=action,
        entity=entity,
        entity_id=str(entity_id),
        data=canonical,
        prev_hash=prev_hash,
        hash=_digest(prev_hash, canonical),
    )
    db.add(entry)
    db.flush()
    return entry


def verify_chain(db: Session) -> tuple[bool, str]:
    rows = db.execute(select(AuditLog).order_by(AuditLog.id.asc())).scalars().all()
    prev = "genesis"
    for row in rows:
        if row.prev_hash != prev:
            return False, f"broken link at audit id {row.id}"
        if _digest(row.prev_hash, row.data) != row.hash:
            return False, f"hash mismatch at audit id {row.id}"
        prev = row.hash
    return True, f"{len(rows)} entries verified"
