"""Owner control API: company, agents, projects, tasks, audit and commands."""
from __future__ import annotations

import json

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents.registry import all_agents
from ..config import Settings, get_settings
from ..db import get_db
from ..deps import require_owner
from ..models import (
    AgentRecord,
    AgentMessage,
    AuditLog,
    Customer,
    Improvement,
    KnowledgeItem,
    LifecycleRun,
    Opportunity,
    OwnerRequest,
    Payment,
    Product,
    Project,
    ServiceRequirement,
    TaskRecord,
)
from ..schemas import ResolveRequest, TaskCreate
from ..services import audit, commands, finance, notifications, owner_requests, portfolio, tasks
from ..services.acquisition import coverage
from ..services.lifecycle import company_status

router = APIRouter(prefix="/api", tags=["company"], dependencies=[Depends(require_owner)])


def _task(task: TaskRecord) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "kind": task.kind,
        "assigned_to": task.assigned_to,
        "created_by": task.created_by,
        "priority": task.priority,
        "status": task.status,
        "attempts": task.attempts,
        "max_attempts": task.max_attempts,
        "error": task.error,
        "result": json.loads(task.result or "{}"),
        "project_id": task.project_id,
        "created_at": task.created_at.isoformat() if task.created_at else None,
    }


@router.get("/status")
def status(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return company_status(db, settings)


@router.get("/agents")
def agents(db: Session = Depends(get_db)):
    rows = db.execute(select(AgentRecord).order_by(AgentRecord.id)).scalars().all()
    definitions = {a.slug: a for a in all_agents()}
    return [
        {
            "slug": row.slug,
            "name": row.name,
            "title": row.title,
            "mission": row.mission,
            "status": row.status,
            "permissions": json.loads(row.permissions or "[]"),
            "skills": definitions[row.slug].skills if row.slug in definitions else [],
            "tasks_completed": row.tasks_completed,
            "tasks_failed": row.tasks_failed,
            "performance_score": row.performance_score,
            "last_heartbeat": row.last_heartbeat.isoformat() if row.last_heartbeat else None,
        }
        for row in rows
    ]


@router.get("/agent-messages")
def agent_messages(limit: int = 50, db: Session = Depends(get_db)):
    rows = db.execute(select(AgentMessage).order_by(AgentMessage.id.desc()).limit(min(limit, 200))).scalars()
    return [
        {
            "id": m.id,
            "sender": m.sender,
            "recipient": m.recipient,
            "kind": m.kind,
            "content": m.content,
            "task_id": m.task_id,
            "created_at": m.created_at.isoformat(),
        }
        for m in rows
    ]


@router.get("/projects")
def projects(db: Session = Depends(get_db)):
    rows = db.execute(select(Project).order_by(Project.id.desc())).scalars().all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "slug": p.slug,
            "description": p.description,
            "status": p.status,
            "owner_agent": p.owner_agent,
            "budget_cents": p.budget_cents,
            "spent_cents": p.spent_cents,
            "revenue_cents": p.revenue_cents,
            "target_revenue_cents": p.target_revenue_cents,
            "success_criteria": p.success_criteria,
            "kill_criteria": p.kill_criteria,
            "stop_reason": p.stop_reason,
            "created_at": p.created_at.isoformat(),
        }
        for p in rows
    ]


@router.get("/portfolio")
def portfolio_overview(db: Session = Depends(get_db)):
    portfolio.sync_revenue(db)
    db.commit()
    return portfolio.summary(db)


@router.get("/opportunities")
def opportunities(db: Session = Depends(get_db)):
    rows = db.execute(select(Opportunity).order_by(Opportunity.total_score.desc())).scalars().all()
    return [
        {
            "id": o.id,
            "title": o.title,
            "summary": o.summary,
            "sources": json.loads(o.sources or "[]"),
            "demand_score": o.demand_score,
            "competition_score": o.competition_score,
            "legal_risk": o.legal_risk,
            "complexity": o.complexity,
            "total_score": o.total_score,
            "status": o.status,
            "decision_reason": o.decision_reason,
            "created_at": o.created_at.isoformat(),
        }
        for o in rows
    ]


@router.get("/tasks")
def task_list(status_filter: str | None = None, limit: int = 100, db: Session = Depends(get_db)):
    stmt = select(TaskRecord).order_by(TaskRecord.id.desc()).limit(min(limit, 300))
    if status_filter:
        stmt = stmt.where(TaskRecord.status == status_filter)
    return [_task(t) for t in db.execute(stmt).scalars()]


@router.post("/tasks", status_code=201)
def create_task(body: TaskCreate, db: Session = Depends(get_db)):
    known = {a.slug for a in all_agents()}
    if body.assigned_to not in known:
        raise HTTPException(status_code=400, detail=f"unknown agent, use one of {sorted(known)}")
    task = tasks.enqueue(
        db,
        title=body.title,
        assigned_to=body.assigned_to,
        kind=body.kind,
        description=body.description,
        created_by="owner",
        priority=body.priority,
        payload=body.payload,
    )
    db.commit()
    return _task(task)


@router.get("/logs")
def logs(limit: int = 100, db: Session = Depends(get_db)):
    ok, message = audit.verify_chain(db)
    rows = db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 500))).scalars()
    return {
        "chain_ok": ok,
        "chain_message": message,
        "entries": [
            {
                "id": r.id,
                "actor": r.actor,
                "action": r.action,
                "entity": r.entity,
                "entity_id": r.entity_id,
                "data": json.loads(r.data or "{}"),
                "hash": r.hash,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.get("/knowledge")
def knowledge(query: str = "", limit: int = 50, db: Session = Depends(get_db)):
    from ..services import memory

    if query:
        rows = memory.search_knowledge(db, query, limit=min(limit, 100))
    else:
        rows = db.execute(select(KnowledgeItem).order_by(KnowledgeItem.id.desc()).limit(min(limit, 100))).scalars()
    return [
        {
            "id": k.id,
            "title": k.title,
            "content": k.content,
            "source_url": k.source_url,
            "tags": k.tags,
            "author": k.author,
            "created_at": k.created_at.isoformat(),
        }
        for k in rows
    ]


@router.get("/services")
def services(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    rows = db.execute(select(ServiceRequirement).order_by(ServiceRequirement.id.desc())).scalars().all()
    return {
        "coverage": coverage(db, settings),
        "requirements": [
            {
                "id": r.id,
                "name": r.name,
                "category": r.category,
                "requested_by": r.requested_by,
                "why_needed": r.why_needed,
                "alternatives": json.loads(r.alternatives or "[]"),
                "estimated_cost_cents": r.estimated_cost_cents,
                "provider": r.provider,
                "needs_owner": r.needs_owner,
                "status": r.status,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.get("/owner-requests")
def owner_request_list(db: Session = Depends(get_db)):
    rows = db.execute(select(OwnerRequest).order_by(OwnerRequest.id.desc())).scalars().all()
    return [
        {
            "id": r.id,
            "reference": r.reference,
            "service": r.service,
            "requested_by": r.requested_by,
            "reason": r.reason,
            "required_action": r.required_action,
            "expected_benefit": r.expected_benefit,
            "alternatives": json.loads(r.alternatives or "[]"),
            "estimated_cost_cents": r.estimated_cost_cents,
            "status": r.status,
            "task_id": r.task_id,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/owner-requests/{reference}/resolve")
def resolve_request(reference: str, body: ResolveRequest, db: Session = Depends(get_db)):
    try:
        request = owner_requests.resolve(db, reference, approve=body.approve, note=body.note)
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"reference": request.reference, "status": request.status}


@router.get("/improvements")
def improvements(db: Session = Depends(get_db)):
    rows = db.execute(select(Improvement).order_by(Improvement.id.desc())).scalars().all()
    return [
        {
            "id": i.id,
            "title": i.title,
            "area": i.area,
            "problem": i.problem,
            "proposal": i.proposal,
            "expected_benefit": i.expected_benefit,
            "status": i.status,
            "created_at": i.created_at.isoformat(),
        }
        for i in rows
    ]


@router.get("/lifecycle")
def lifecycle(limit: int = 20, db: Session = Depends(get_db)):
    rows = db.execute(select(LifecycleRun).order_by(LifecycleRun.id.desc()).limit(limit)).scalars()
    return [
        {"id": r.id, "loop": r.loop, "status": r.status, "summary": json.loads(r.summary or "{}"), "started_at": r.started_at.isoformat()}
        for r in rows
    ]


@router.get("/report")
def report(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return {"text": commands.handle(db, "/report", settings=settings)}


@router.post("/commands")
def run_command(body: dict = Body(...), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    text = str(body.get("text", ""))[:4000]
    if not text:
        raise HTTPException(status_code=400, detail="text is required")
    reply = commands.handle(db, text, settings=settings)
    db.commit()
    return {"reply": reply}


@router.post("/pause")
def pause(db: Session = Depends(get_db)):
    finance.set_setting(db, "autonomous_paused", "1")
    audit.record(db, actor="owner", action="system.paused", entity="company", data={})
    db.commit()
    return {"paused": True}


@router.post("/resume")
def resume(db: Session = Depends(get_db)):
    finance.set_setting(db, "autonomous_paused", "0")
    audit.record(db, actor="owner", action="system.resumed", entity="company", data={})
    db.commit()
    return {"paused": False}
