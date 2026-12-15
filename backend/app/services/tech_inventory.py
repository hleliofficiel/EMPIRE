"""Capability matrix: which tool/provider covers which capability."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CapabilityMatrix


def set_capability(db: Session, *, capability: str, provider: str, state: str = "DEPLOYED", notes: str = "", tech_candidate_id: int | None = None) -> CapabilityMatrix:
    existing = db.execute(select(CapabilityMatrix).where(CapabilityMatrix.capability == capability)).scalar_one_or_none()
    if existing is None:
        row = CapabilityMatrix(capability=capability, provider=provider, state=state, notes=notes, tech_candidate_id=tech_candidate_id)
        db.add(row)
        db.flush()
        return row
    existing.provider = provider
    existing.state = state
    existing.notes = notes or existing.notes
    existing.tech_candidate_id = tech_candidate_id or existing.tech_candidate_id
    db.flush()
    return existing


def list_capabilities(db: Session) -> list[CapabilityMatrix]:
    return list(db.execute(select(CapabilityMatrix).order_by(CapabilityMatrix.capability)).scalars())


def get_capability(db: Session, capability: str) -> CapabilityMatrix | None:
    return db.execute(select(CapabilityMatrix).where(CapabilityMatrix.capability == capability)).scalar_one_or_none()
