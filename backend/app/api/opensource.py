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
from ..services import observability, workflows, mcp_gateway, model_intelligence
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


# ---------------- observability ---------------- #
@router.get("/observability/system")
def obs_system(days: int = 30, db: Session = Depends(get_db)):
    return observability.system_metrics(db, days=days)


@router.get("/observability/agents")
def obs_agents(days: int = 30, db: Session = Depends(get_db)):
    return observability.agent_metrics(db, days=days)


# ---------------- workflows ---------------- #
@router.post("/workflows/run")
def workflow_run(body: dict = Body(...), db: Session = Depends(get_db)):
    steps = body.get("steps") or []
    tasks_out = workflows.run_workflow(db, name=str(body.get("name", "workflow")), steps=steps, created_by=str(body.get("created_by", "owner")))
    return {"task_ids": [t.id for t in tasks_out]}


@router.post("/workflows/execute-step/{task_id}")
def workflow_exec(task_id: int, db: Session = Depends(get_db)):
    task = db.get(TaskRecord, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="task not found")
    result = workflows.execute_step(db, task)
    return {"ok": True, "result": result}


# ---------------- mcp ---------------- #
@router.post("/mcp/discover")
def mcp_discover(body: dict = Body(...)):
    tools = mcp_gateway.discover_tools(str(body.get("server_url", "")))
    return {"tools": tools}


@router.post("/mcp/import")
def mcp_import(body: dict = Body(...), db: Session = Depends(get_db)):
    n = mcp_gateway.import_tools(db, str(body.get("server_url", "")), str(body.get("server_name", "srv")))
    return {"imported": n}


@router.post("/mcp/call")
def mcp_call(body: dict = Body(...)):
    return mcp_gateway.call_mcp(str(body.get("server_url", "")), str(body.get("tool", "")), body.get("args") or {})


# ---------------- model intelligence ---------------- #
@router.get("/models/routing")
def models_routing():
    return model_intelligence.routing_table()


@router.get("/models/costs")
def models_costs(days: int = 30, db: Session = Depends(get_db)):
    return model_intelligence.cost_summary(db, days=days)
