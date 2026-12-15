"""Reflection: agents evaluate their own work and learn.

After a task finishes, reflect() scores the outcome, writes a lesson into
layered memory, and proposes a safe improvement when something went wrong.
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from ..models import Improvement, TaskRecord
from . import improvements as improvements_svc
from . import memory_cortex


def _score_result(result: dict | None, error: str) -> float:
    if error:
        return 0.0
    if not result:
        return 0.5
    # heuristic: more keys/content => better
    size = len(json.dumps(result, default=str))
    score = min(1.0, 0.4 + size / 4000.0)
    if result.get("ok") is False or result.get("blocked"):
        score = min(score, 0.4)
    if result.get("error"):
        score = 0.2
    return round(score, 3)


def reflect(
    db: Session,
    *,
    agent_slug: str,
    task: TaskRecord,
    result: dict | None = None,
    error: str = "",
    settings: Any = None,
) -> dict:
    score = _score_result(result, error)
    outcome = "success" if score >= 0.7 else ("partial" if score >= 0.4 else "failure")
    lesson = _lesson_text(task, result, error, score)
    ep = memory_cortex.record_episode(
        db,
        agent_slug=agent_slug,
        title=f"Task: {task.title}",
        content=f"Kind={task.kind}. Result={json.dumps(result or {}, default=str)[:1500]}. Error={error[:500]}. Score={score}",
        kind="reflection",
        task_id=task.id,
        outcome=outcome,
        importance=3 if outcome != "success" else 1,
        tags=f"reflection,{task.kind},{outcome}",
    )
    # durable fact for failures
    if outcome == "failure":
        memory_cortex.learn_fact(
            db,
            agent_slug=agent_slug,
            subject=agent_slug,
            predicate="struggled_with",
            obj=f"{task.kind}: {task.title} ({error[:200]})",
            confidence=0.8,
            importance=3,
            source_episode_id=ep.id,
        )
    # propose improvement on failure
    improvement_id = None
    if outcome == "failure":
        imp = improvements_svc.propose(
            db,
            title=f"Improve handling of {task.kind} tasks",
            area="agent",
            problem=f"Agent {agent_slug} failed task #{task.id}: {error[:300]}",
            proposal="Review the failing code path, add a guard, and add a test covering this case.",
            expected_benefit="Fewer repeated failures and better task success rate.",
            created_by=agent_slug,
        )
        improvement_id = imp.id
    return {
        "score": score,
        "outcome": outcome,
        "episode_id": ep.id,
        "improvement_id": improvement_id,
        "retry_recommended": outcome == "failure" and task.attempts < task.max_attempts,
    }


def _lesson_text(task: TaskRecord, result: dict | None, error: str, score: float) -> str:
    if error:
        return f"Failed: {error[:200]}"
    return f"Completed with score {score}: {task.title}"


def should_retry(reflection: dict) -> bool:
    return bool(reflection.get("retry_recommended"))
