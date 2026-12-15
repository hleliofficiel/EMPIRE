"""Owner API for the expanded agent capabilities.

Covers owner Q&A, agent self-development, the per-agent private browser and
website accounts. Credentials never leave the server.
"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..agents.registry import AGENTS_BY_SLUG
from ..config import Settings, get_settings
from ..db import get_db
from ..deps import require_owner
from ..models import (
    BrowserActivity,
    BrowserProfile,
    Improvement,
    SelfDevelopmentRun,
    WebAccount,
)
from ..services import browser, owner_qa, self_development, tasks

router = APIRouter(prefix="/api", tags=["capabilities"], dependencies=[Depends(require_owner)])


@router.get("/capabilities")
def capabilities(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    status = browser.engine_status(settings)
    return {
        "owner_qa": {"available": True, "ai": settings.ai_enabled},
        "self_development": {
            "runs": int(db.execute(select(func.count(SelfDevelopmentRun.id))).scalar_one()),
            "open_improvements": int(
                db.execute(select(func.count(Improvement.id)).where(Improvement.status == "proposed")).scalar_one()
            ),
            "latest": [
                {
                    "id": r.id,
                    "agent": r.agent_slug,
                    "tasks_reviewed": r.tasks_reviewed,
                    "tasks_failed": r.tasks_failed,
                    "lessons": r.lessons,
                    "improvements": r.improvement_ids,
                    "created_at": r.created_at.isoformat(),
                }
                for r in self_development.recent_runs(db, limit=5)
            ],
        },
        "browser": {
            "enabled": status["enabled"],
            "engine": status["engine"],
            "can_register": status["can_register"],
            "chromium_installed": status["chromium_installed"],
            "allowed_domains": browser.allowed_domains(settings),
            "profiles": browser.profile_summary(db),
        },
        "accounts": [browser.account_view(a) for a in db.execute(select(WebAccount).order_by(WebAccount.id.desc())).scalars()],
    }


@router.get("/browser/profiles")
def browser_profiles(db: Session = Depends(get_db)):
    return browser.profile_summary(db)


@router.get("/browser/activity")
def browser_activity(agent: str | None = None, limit: int = 50, db: Session = Depends(get_db)):
    stmt = select(BrowserActivity).order_by(BrowserActivity.id.desc()).limit(min(limit, 200))
    if agent:
        stmt = stmt.where(BrowserActivity.agent_slug == agent)
    return [
        {
            "id": row.id,
            "agent": row.agent_slug,
            "action": row.action,
            "url": row.url,
            "status": row.status,
            "detail": row.detail,
            "screenshot_path": row.screenshot_path,
            "created_at": row.created_at.isoformat(),
        }
        for row in db.execute(stmt).scalars()
    ]


@router.get("/accounts")
def accounts(db: Session = Depends(get_db)):
    rows = db.execute(select(WebAccount).order_by(WebAccount.id.desc())).scalars()
    return [browser.account_view(a) for a in rows]


@router.post("/agents/{slug}/self-develop", status_code=201)
def self_develop(slug: str, db: Session = Depends(get_db)):
    if slug not in AGENTS_BY_SLUG:
        raise HTTPException(status_code=404, detail=f"unknown agent, use one of {sorted(AGENTS_BY_SLUG)}")
    task = tasks.enqueue(
        db,
        title=f"Self-development review for {slug}",
        assigned_to=slug,
        kind="self_develop",
        created_by="owner",
        priority=2,
        dedupe_key=f"selfdev:{slug}:manual",
    )
    db.commit()
    return {"task_id": task.id, "agent": slug, "status": task.status}


@router.post("/qa")
def ask(body: dict = Body(...), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    question = str(body.get("question", "")).strip()[:2000]
    if not question:
        raise HTTPException(status_code=400, detail="question is required")
    reply = owner_qa.answer(db, question, settings=settings, actor="owner")
    db.commit()
    return {"reply": reply}
