"""Owner API for open-source discovery, technology inventory and verification."""
from __future__ import annotations

import json
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_db
from ..deps import require_owner
from ..models import CapabilityMatrix, TaskRecord, TaskVerification, TechCandidate
from ..services import opensource_discovery, tech_inventory, verification

router = APIRouter(prefix="/api", tags=["opensource"], dependencies=[Depends(require_owner)])


@router.post("/opensource/discover")
def discover(body: dict = Body(default={}), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    cats = body.get("categories")
    limit = int(body.get("limit_per", 5))
    created = opensource_discovery.discover(db, settings=settings, categories=cats, limit_per=limit)
    return {"discovered": len(created), "ids": [c.id for c in created]}


@router.post("/opensource/evaluate")
def evaluate(db: Session = Depends(get_db)):
    n = opensource_discovery.evaluate_all(db)
    return {"evaluated": n}


@router.get("/opensource/candidates")
def candidates(state: str | None = None, db: Session = Depends(get_db)):
    stmt = select(TechCandidate).order_by(TechCandidate.stars.desc())
    if state:
        stmt = stmt.where(TechCandidate.state == state)
    rows = list(db.execute(stmt).scalars())
    return [{"id": r.id, "name": r.name, "repo_url": r.repo_url, "category": r.category, "license": r.license, "stars": r.stars, "state": r.state, "security_notes": r.security_notes, "last_commit_at": r.last_commit_at} for r in rows]


@router.post("/opensource/candidates/{candidate_id}/state")
def set_state(candidate_id: int, body: dict = Body(...), db: Session = Depends(get_db)):
    c = opensource_discovery.set_state(db, candidate_id, str(body.get("state", "UNDER_REVIEW")), str(body.get("notes", "")))
    if c is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    return {"id": c.id, "state": c.state}


@router.get("/opensource/inventory")
def inv(db: Session = Depends(get_db)):
    return opensource_discovery.inventory(db)


@router.get("/capabilities/matrix")
def matrix_list(db: Session = Depends(get_db)):
    rows = tech_inventory.list_capabilities(db)
    return [{"capability": r.capability, "provider": r.provider, "state": r.state, "notes": r.notes} for r in rows]


@router.post("/capabilities/matrix")
def matrix_set(body: dict = Body(...), db: Session = Depends(get_db)):
    row = tech_inventory.set_capability(
        db,
        capability=str(body.get("capability", "")),
        provider=str(body.get("provider", "")),
        state=str(body.get("state", "DEPLOYED")),
        notes=str(body.get("notes", "")),
        tech_candidate_id=body.get("tech_candidate_id"),
    )
    db.commit()
    return {"capability": row.capability, "provider": row.provider, "state": row.state}


@router.post("/tasks/{task_id}/evidence")
def add_evidence(task_id: int, body: dict = Body(...), db: Session = Depends(get_db)):
    if db.get(TaskRecord, task_id) is None:
        raise HTTPException(status_code=404, detail="task not found")
    v = verification.add_evidence(db, task_id=task_id, kind=str(body.get("kind", "manual")), evidence=body.get("evidence") or {})
    db.commit()
    return {"id": v.id, "kind": v.kind}


@router.post("/tasks/{task_id}/verify")
def verify_task(task_id: int, body: dict = Body(default={}), db: Session = Depends(get_db)):
    if db.get(TaskRecord, task_id) is None:
        raise HTTPException(status_code=404, detail="task not found")
    v = verification.verify(db, task_id=task_id, verified_by=str(body.get("verified_by", "owner")), note=str(body.get("note", "")))
    db.commit()
    return {"verified": True, "id": v.id if v else None}


@router.get("/tasks/{task_id}/verification")
def verification_status(task_id: int, db: Session = Depends(get_db)):
    return verification.status(db, task_id)
