"""Owner API for the cognitive layer.

Memory, knowledge graph, tool registry, tracing, approval inbox and
dynamic specialist agents.
"""
from __future__ import annotations

import json
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..agents.registry import AGENTS_BY_SLUG
from ..config import Settings, get_settings
from ..db import get_db
from ..deps import require_owner
from ..models import (
    ApprovalRequest,
    Entity,
    EntityRelation,
    MemoryEpisode,
    MemoryFact,
    MemorySkill,
    SpecialistAgent,
    ToolDefinition,
    ToolInvocation,
    TraceSpan,
)
from ..services import approvals, knowledge_graph, memory_cortex, tool_registry, tracing, agent_factory, skills as skills_service

router = APIRouter(prefix="/api", tags=["cognitive"], dependencies=[Depends(require_owner)])


# ---------------- memory ---------------- #
@router.get("/memory/stats")
def memory_stats(agent: str | None = None, db: Session = Depends(get_db)):
    return memory_cortex.stats(db, agent_slug=agent)


@router.get("/memory/episodes")
def memory_episodes(agent: str, q: str = "", limit: int = 20, db: Session = Depends(get_db)):
    rows = memory_cortex.recall_episodes(db, agent_slug=agent, query=q or agent, limit=min(limit, 100))
    return [{"id": r.id, "title": r.title, "outcome": r.outcome, "importance": r.importance, "content": r.content[:500], "created_at": r.created_at.isoformat()} for r in rows]


@router.get("/memory/facts")
def memory_facts(agent: str, q: str = "", limit: int = 20, db: Session = Depends(get_db)):
    rows = memory_cortex.recall_facts(db, agent_slug=agent, query=q or agent, limit=min(limit, 100))
    return [{"id": r.id, "subject": r.subject, "predicate": r.predicate, "object": r.object, "confidence": r.confidence, "importance": r.importance, "use_count": r.use_count} for r in rows]


@router.post("/memory/facts")
def memory_learn_fact(body: dict = Body(...), db: Session = Depends(get_db)):
    fact = memory_cortex.learn_fact(
        db,
        agent_slug=str(body.get("agent", "shared")),
        subject=str(body.get("subject", "")),
        predicate=str(body.get("predicate", "")),
        obj=str(body.get("object", "")),
        confidence=float(body.get("confidence", 1.0)),
        importance=int(body.get("importance", 1)),
    )
    db.commit()
    return {"id": fact.id}


@router.post("/memory/consolidate")
def memory_consolidate(body: dict = Body(default={}), db: Session = Depends(get_db)):
    out = memory_cortex.consolidate(db, agent_slug=body.get("agent"), older_than_days=int(body.get("days", 14)))
    db.commit()
    return out


@router.post("/memory/skills")
def memory_learn_skill(body: dict = Body(...), db: Session = Depends(get_db)):
    skill = memory_cortex.learn_skill(
        db,
        agent_slug=str(body.get("agent", "shared")),
        name=str(body.get("name", "")),
        description=str(body.get("description", "")),
        steps=body.get("steps") or [],
        tags=str(body.get("tags", "")),
    )
    db.commit()
    return {"id": skill.id, "name": skill.name}


@router.get("/memory/skills")
def memory_skills(agent: str, q: str = "", db: Session = Depends(get_db)):
    rows = memory_cortex.find_skills(db, agent_slug=agent, query=q, limit=20)
    return [{"id": r.id, "name": r.name, "description": r.description, "success_rate": r.success_rate, "use_count": r.use_count, "steps": json.loads(r.steps or "[]")} for r in rows]


# ---------------- skills library ---------------- #
@router.get("/skills")
def skills_list(agent: str | None = None, q: str = "", limit: int = 200, db: Session = Depends(get_db)):
    skills_service.ensure_seeded(db)
    db.commit()
    rows = skills_service.list_skills(db, agent_slug=agent, query=q, limit=min(limit, 500))
    return [{"id": r.id, "name": r.name, "description": r.description, "success_rate": r.success_rate, "use_count": r.use_count, "steps": json.loads(r.steps or "[]"), "tags": r.tags} for r in rows]


@router.post("/skills/seed")
def skills_seed(body: dict = Body(default={}), db: Session = Depends(get_db)):
    added = skills_service.ensure_seeded(db, agent_slug=str(body.get("agent", "shared")))
    db.commit()
    return {"added": added, "total": skills_service.count_skills(db, agent_slug=str(body.get("agent", "shared")))}


@router.get("/skills/count")
def skills_count(agent: str | None = None, db: Session = Depends(get_db)):
    skills_service.ensure_seeded(db)
    db.commit()
    return {"count": skills_service.count_skills(db, agent_slug=agent)}


# ---------------- knowledge graph ---------------- #
@router.get("/graph/entities")
def graph_entities(kind: str | None = None, q: str = "", agent: str | None = None, db: Session = Depends(get_db)):
    rows = knowledge_graph.find_entities(db, kind=kind, query=q, agent_slug=agent, limit=50)
    return [{"id": r.id, "kind": r.kind, "name": r.name, "attributes": json.loads(r.attributes or "{}"), "importance": r.importance} for r in rows]


@router.post("/graph/entities")
def graph_upsert_entity(body: dict = Body(...), db: Session = Depends(get_db)):
    ent = knowledge_graph.upsert_entity(
        db,
        kind=str(body.get("kind", "concept")),
        name=str(body.get("name", "")),
        attributes=body.get("attributes") or {},
        agent_slug=str(body.get("agent", "shared")),
        importance=int(body.get("importance", 1)),
    )
    db.commit()
    return {"id": ent.id}


@router.post("/graph/relations")
def graph_add_relation(body: dict = Body(...), db: Session = Depends(get_db)):
    rel = knowledge_graph.add_relation(
        db,
        from_id=int(body["from_id"]),
        to_id=int(body["to_id"]),
        relation=str(body.get("relation", "related")),
        weight=float(body.get("weight", 1.0)),
        evidence=str(body.get("evidence", "")),
    )
    db.commit()
    return {"id": rel.id}


@router.get("/graph/neighbors/{entity_id}")
def graph_neighbors(entity_id: int, depth: int = 1, db: Session = Depends(get_db)):
    return knowledge_graph.neighbors(db, entity_id, depth=min(depth, 3))


# ---------------- tools ---------------- #
@router.get("/tools")
def tools_list(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    tool_registry.ensure_seeded(db, settings)
    rows = tool_registry.list_tools(db)
    return [{"name": r.name, "description": r.description, "schema": json.loads(r.schema or "{}"), "enabled": r.enabled, "builtin": r.is_builtin, "open_source": r.open_source, "permission": r.permission} for r in rows]


@router.post("/tools/call")
def tools_call(body: dict = Body(...), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    tool_registry.ensure_seeded(db, settings)
    try:
        res = tool_registry.call_tool(
            db,
            name=str(body.get("tool", "")),
            args=body.get("args") or {},
            agent_slug=str(body.get("agent", "ceo")),
            settings=settings,
            task_id=body.get("task_id"),
        )
        db.commit()
        return {"ok": True, "result": res}
    except Exception as exc:  # noqa: BLE001
        db.commit()
        return {"ok": False, "error": str(exc)}


@router.get("/tools/invocations")
def tool_invocations(agent: str | None = None, limit: int = 50, db: Session = Depends(get_db)):
    stmt = select(ToolInvocation).order_by(ToolInvocation.id.desc()).limit(min(limit, 200))
    if agent:
        stmt = stmt.where(ToolInvocation.agent_slug == agent)
    return [{"id": r.id, "tool": r.tool_name, "agent": r.agent_slug, "ok": r.ok, "error": r.error, "latency_ms": r.latency_ms, "created_at": r.created_at.isoformat()} for r in db.execute(stmt).scalars()]


# ---------------- traces ---------------- #
@router.get("/traces")
def traces_list(limit: int = 20, db: Session = Depends(get_db)):
    return tracing.recent_traces(db, limit=min(limit, 100))


@router.get("/traces/{trace_id}")
def trace_detail(trace_id: str, db: Session = Depends(get_db)):
    from sqlalchemy import select as _select

    rows = list(db.execute(_select(TraceSpan).where(TraceSpan.trace_id == trace_id).order_by(TraceSpan.id)).scalars())
    return [{"id": r.id, "parent_id": r.parent_id, "name": r.name, "kind": r.kind, "agent": r.agent_slug, "status": r.status, "cost_cents": r.cost_cents, "tokens": r.prompt_tokens + r.completion_tokens, "started_at": r.started_at.isoformat() if r.started_at else None, "finished_at": r.finished_at.isoformat() if r.finished_at else None, "data": tracing.json_loads(r.data)} for r in rows]


# ---------------- approvals ---------------- #
@router.get("/approvals")
def approvals_list(status: str | None = None, db: Session = Depends(get_db)):
    rows = approvals.pending(db) if status == "pending" else approvals.all_requests(db)
    return [{"reference": r.reference, "action": r.action, "requested_by": r.requested_by, "status": r.status, "reason": r.reason, "created_at": r.created_at.isoformat(), "decided_at": r.decided_at.isoformat() if r.decided_at else None, "decision_note": r.decision_note} for r in rows]


@router.post("/approvals")
def approvals_request(body: dict = Body(...), db: Session = Depends(get_db)):
    apr = approvals.request(
        db,
        action=str(body.get("action", "")),
        requested_by=str(body.get("requested_by", "agent")),
        payload=body.get("payload") or {},
        reason=str(body.get("reason", "")),
        task_id=body.get("task_id"),
    )
    db.commit()
    return {"reference": apr.reference, "status": apr.status}


@router.post("/approvals/{reference}/decide")
def approvals_decide(reference: str, body: dict = Body(...), db: Session = Depends(get_db)):
    apr = approvals.decide(
        db,
        reference=reference,
        approved=bool(body.get("approved", False)),
        decided_by=str(body.get("decided_by", "owner")),
        note=str(body.get("note", "")),
    )
    if apr is None:
        raise HTTPException(status_code=404, detail="approval not found")
    db.commit()
    return {"reference": apr.reference, "status": apr.status}


# ---------------- specialists ---------------- #
@router.get("/specialists")
def specialists_list(db: Session = Depends(get_db)):
    rows = agent_factory.list_specialists(db)
    return [{"slug": r.slug, "name": r.name, "role": r.role, "status": r.status, "tools": json.loads(r.tools or "[]"), "parent": r.parent_slug} for r in rows]


@router.post("/specialists")
def specialists_spawn(body: dict = Body(...), db: Session = Depends(get_db)):
    spec = agent_factory.spawn(
        db,
        slug=str(body.get("slug", "")),
        name=str(body.get("name", "")),
        role=str(body.get("role", "specialist")),
        system_prompt=str(body.get("system_prompt", "")),
        tools=body.get("tools") or [],
        parent_slug=str(body.get("parent", "ceo")),
    )
    db.commit()
    return {"slug": spec.slug, "name": spec.name}
