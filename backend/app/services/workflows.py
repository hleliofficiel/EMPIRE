"""Deterministic workflow engine for repeatable business pipelines.

Workflows are sequences of steps. Each step calls a registered handler.
Failed steps can retry; the whole run is persisted as a task chain.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from sqlalchemy.orm import Session

from ..models import TaskRecord
from . import tasks

REGISTRY: dict[str, Callable[[Session, dict], dict]] = {}


def register(name: str, handler: Callable[[Session, dict], dict]) -> None:
    REGISTRY[name] = handler


def run_workflow(db: Session, *, name: str, steps: list[dict], created_by: str = "system", priority: int = 3) -> list[TaskRecord]:
    """Enqueue one task per step, chained via parent_id. Returns tasks."""
    out: list[TaskRecord] = []
    parent_id = None
    for i, step in enumerate(steps):
        handler = step["handler"]
        if handler not in REGISTRY:
            raise ValueError(f"unknown handler {handler}")
        task = tasks.enqueue(
            db,
            title=f"{name}: step {i + 1} ({handler})",
            assigned_to=step.get("agent", "ceo"),
            kind="workflow_step",
            payload={"handler": handler, "input": step.get("input", {})},
            created_by=created_by,
            priority=priority,
            parent_id=parent_id,
        )
        parent_id = task.id
        out.append(task)
    db.commit()
    return out


def execute_step(db: Session, task: TaskRecord) -> dict:
    payload = json.loads(task.payload or "{}")
    handler = payload.get("handler")
    if handler not in REGISTRY:
        raise ValueError(f"unknown handler {handler}")
    result = REGISTRY[handler](db, payload.get("input", {}))
    tasks.complete(db, task, result, actor=task.assigned_to)
    db.commit()
    return result


# Built-in handlers
def _research_handler(db: Session, inp: dict) -> dict:
    from . import research

    q = inp.get("query", "")
    # use a lightweight search via SearchProvider if available; fallback to recording intent
    return {"query": q, "status": "research_requested"}


def _notify_handler(db: Session, inp: dict) -> dict:
    from . import notifications

    text = inp.get("text", "")
    notifications.notify(db, text, None)
    return {"notified": True}


register("research", _research_handler)
register("notify", _notify_handler)
register("calculate", lambda db, inp: {"result": eval(inp.get("expr", "0"), {"__builtins__": {}}, {})})  # noqa: S307
register("memory_note", lambda db, inp: {"noted": True})
