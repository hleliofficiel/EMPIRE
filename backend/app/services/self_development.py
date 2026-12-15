"""Agent self-development: review own work, learn and propose improvements.

Every agent can review its own performance: completed and failed tasks,
failure kinds and score. It writes lessons to its long-term memory, publishes a
review to the shared knowledge base, and turns repeated failures into
improvement proposals (with rollback, using the allow-list in improvements.py).

Security, money, reserve and owner-privilege settings stay protected and can
never be changed by self-development.
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import AgentRecord, Improvement, SelfDevelopmentRun, TaskRecord
from . import audit, improvements, memory


def review(db: Session, agent, settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    record = agent.ensure_registered(db)
    rows = list(
        db.execute(select(TaskRecord).where(TaskRecord.assigned_to == agent.slug).order_by(TaskRecord.id.desc()).limit(200)).scalars()
    )
    failed = [t for t in rows if t.status == "failed"]
    by_kind = Counter(t.kind for t in failed)
    failures = sorted(by_kind.items(), key=lambda item: (-item[1], item[0]))
    total = record.tasks_completed + record.tasks_failed
    rate = round(record.tasks_completed / total, 3) if total else None

    findings = [
        f"Completed tasks: {record.tasks_completed}",
        f"Failed tasks: {record.tasks_failed}",
        f"Success rate: {rate if rate is not None else 'no finished tasks yet'}",
        f"Recent tasks reviewed: {len(rows)}",
    ]
    if failures:
        findings.append("Failure kinds: " + ", ".join(f"{kind} x{count}" for kind, count in failures))

    lessons = []
    improvement_ids: list[int] = []
    for kind, count in failures[:3]:
        lessons.append(f"Add a validation checkpoint before '{kind}' work is marked done ({count} failure(s)).")
        imp = improvements.propose(
            db,
            title=f"{agent.slug}: improve failing '{kind}' tasks",
            area=agent.slug,
            problem=f"Agent {agent.slug} has {count} failed task(s) of kind '{kind}'.",
            proposal=(
                "Validate the inputs and expected output of this task kind before starting, "
                "and escalate a missing resource to the owner instead of retrying."
            ),
            expected_benefit="Higher success rate and less wasted AI spend.",
            actor=agent.slug,
        )
        if imp.id not in improvement_ids and imp.status == "proposed":
            improvement_ids.append(imp.id)

    blocked = [t for t in rows if t.status == "blocked"]
    if blocked:
        lessons.append(f"{len(blocked)} task(s) wait for an owner action; check /owner_requests before retrying.")
    if rate is not None and rate < 0.75:
        lessons.append("Review failed task errors first and ask for missing access early.")
        imp = improvements.propose(
            db,
            title=f"{agent.slug}: raise task success rate",
            area=agent.slug,
            problem=f"Success rate is {rate}; {len(failed)} failed task(s) were recorded.",
            proposal="Use a stricter pre-check for required resources and keep tasks smaller.",
            expected_benefit="Fewer failed tasks and a higher performance score.",
            actor=agent.slug,
        )
        if imp.id not in improvement_ids and imp.status == "proposed":
            improvement_ids.append(imp.id)
    if not lessons:
        lessons.append("No failures in the recent window. Keep the current workflow and check again next cycle.")

    open_improvements = db.execute(
        select(func.count(Improvement.id)).where(Improvement.area == agent.slug, Improvement.status == "proposed")
    ).scalar_one()
    focus = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "success_rate": rate,
        "failure_kinds": [{"kind": kind, "count": count} for kind, count in failures[:5]],
        "lessons": lessons,
        "improvement_ids": improvement_ids,
        "open_improvements": int(open_improvements),
    }
    memory.remember(db, agent.slug, "focus", focus, scope="long_term", importance=5)
    memory.remember(db, agent.slug, "self_development:latest", focus, scope="short_term", importance=3)
    memory.add_knowledge(
        db,
        title=f"Self-development review: {agent.name}",
        content=json.dumps({"findings": findings, "lessons": lessons, "improvements": improvement_ids}),
        tags=f"self-development,{agent.slug}",
        author=agent.slug,
    )

    run = SelfDevelopmentRun(
        agent_slug=agent.slug,
        tasks_reviewed=len(rows),
        tasks_failed=len(failed),
        findings="\n".join(findings),
        lessons="\n".join(lessons),
        improvement_ids=json.dumps(improvement_ids),
    )
    db.add(run)
    db.flush()
    audit.record(
        db,
        actor=agent.slug,
        action="agent.self_develop",
        entity="agent",
        entity_id=record.id,
        data={"run_id": run.id, "improvements": improvement_ids, "lessons": lessons[:3]},
    )
    return {
        "agent": agent.slug,
        "run_id": run.id,
        "success_rate": rate,
        "findings": findings,
        "lessons": lessons,
        "improvements": improvement_ids,
        "focus": focus,
    }


def review_all(db: Session, settings: Settings | None = None) -> list[dict]:
    from ..agents.registry import all_agents

    return [review(db, agent, settings) for agent in all_agents(settings)]


def agent_focus(db: Session, slug: str) -> dict | None:
    value = memory.recall(db, slug, "focus", scope="long_term")
    return value if isinstance(value, dict) else None


def recent_runs(db: Session, slug: str | None = None, limit: int = 10) -> list[SelfDevelopmentRun]:
    stmt = select(SelfDevelopmentRun).order_by(SelfDevelopmentRun.id.desc()).limit(limit)
    if slug:
        stmt = stmt.where(SelfDevelopmentRun.agent_slug == slug)
    return list(db.execute(stmt).scalars())
