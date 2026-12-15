"""Owner research endpoint."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_db
from ..deps import require_owner
from ..models import TaskRecord
from ..schemas import ResearchRequest
from ..services import tasks
from ..services.orchestrator import Orchestrator

router = APIRouter(prefix="/api/research", tags=["research"], dependencies=[Depends(require_owner)])


@router.post("")
def start_research(
    body: ResearchRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    task = tasks.enqueue(
        db,
        title=f"Research: {body.query[:120]}",
        assigned_to="research",
        kind="research_topic",
        payload={"query": body.query},
        created_by="owner",
        priority=1,
    )
    db.commit()
    if not body.run_now:
        return {"task_id": task.id, "status": task.status}

    orchestrator = Orchestrator(settings)
    claimed = tasks.claim_next(db, "research", settings)
    db.commit()
    if claimed is None:
        return {"task_id": task.id, "status": task.status, "note": "queued for the worker"}
    result = orchestrator.run_task(db, claimed)
    db.refresh(claimed)
    return {
        "task_id": claimed.id,
        "status": claimed.status,
        "result": result,
        "error": claimed.error,
    }
