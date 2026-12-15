"""Agent orchestration: dispatch tasks, handle blocking, recover stale work."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents.registry import AGENTS_BY_SLUG, build_agent
from ..config import Settings, get_settings
from ..logging_setup import get_logger
from ..models import TaskRecord
from . import tasks
from .ai_providers import ProviderManager, get_manager
from .notifications import Sender
from .research import SearchProvider

log = get_logger(__name__)

# Task kinds that must never be retried blindly.
NON_RETRYABLE = ("owner_command",)


class Orchestrator:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        search_provider: SearchProvider | None = None,
        ai_manager: ProviderManager | None = None,
        sender: Sender | None = None,
    ):
        self.settings = settings or get_settings()
        self.search_provider = search_provider
        self.ai = ai_manager or get_manager(self.settings)
        self.sender = sender

    def agent_for(self, slug: str):
        if slug in AGENTS_BY_SLUG:
            return build_agent(
                slug,
                settings=self.settings,
                search_provider=self.search_provider,
                ai_manager=self.ai,
                sender=self.sender,
            )
        from sqlalchemy import select
        from ..models import SpecialistAgent
        from . import agent_factory

        db = None
        try:
            from ..db import get_session_factory

            db = get_session_factory(self.settings)()
            spec = db.execute(select(SpecialistAgent).where(SpecialistAgent.slug == slug)).scalar_one_or_none()
        finally:
            if db is not None:
                db.close()
        if spec is None:
            raise KeyError(f"unknown agent {slug}")
        return agent_factory.instantiate(spec, settings=self.settings, search_provider=self.search_provider, ai_manager=self.ai, sender=self.sender)

    # -- execution --------------------------------------------------------- #
    def run_task(self, db: Session, task: TaskRecord) -> dict:
        if task.status != "running":
            task.status = "running"
            task.attempts += 1
            task.started_at = datetime.now(timezone.utc)
            db.flush()
        try:
            agent = self.agent_for(task.assigned_to)
        except KeyError:
            tasks.fail(db, task, f"unknown agent '{task.assigned_to}'", self.settings, actor="orchestrator")
            return {"ok": False, "error": "unknown agent"}
        try:
            result = agent.execute(db, task) or {}
            if isinstance(result, dict) and result.get("blocked"):
                task.status = "blocked"
                task.error = str(result.get("reason", "blocked"))[:1000]
                task.finished_at = None
                db.flush()
                return {"ok": False, "blocked": True, "result": result}
            tasks.complete(db, task, result, actor=agent.slug)
            db.commit()
            return {"ok": True, "result": result}
        except PermissionError as exc:
            task.attempts = task.max_attempts
            tasks.fail(db, task, f"permission denied: {exc}", self.settings, actor="orchestrator")
            db.commit()
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            log.warning(
                "task failed",
                extra={"extra_data": {"task_id": task.id, "agent": task.assigned_to, "error": str(exc)[:300]}},
            )
            if task.kind in NON_RETRYABLE:
                task.attempts = task.max_attempts
            tasks.fail(db, task, str(exc), self.settings, actor="orchestrator")
            db.commit()
            return {"ok": False, "error": str(exc)}

    def process_agent(self, db: Session, agent_slug: str, limit: int = 5) -> list[dict]:
        results = []
        for _ in range(limit):
            task = tasks.claim_next(db, agent_slug, self.settings)
            if task is None:
                break
            db.commit()
            results.append(self.run_task(db, task))
        return results

    def process_queue(self, db: Session, limit: int | None = None) -> list[dict]:
        results: list[dict] = []
        budget = limit or self.settings.max_tasks_per_cycle
        for _ in range(budget):
            queued = db.execute(
                select(TaskRecord)
                .where(TaskRecord.status == "queued")
                .order_by(TaskRecord.priority.asc(), TaskRecord.id.asc())
                .limit(1)
            ).scalar_one_or_none()
            if queued is None:
                break
            task = tasks.claim_next(db, queued.assigned_to, self.settings)
            if task is None:
                # Agent is circuit-open or paused: park this one and continue with others.
                queued.status = "blocked"
                queued.error = "agent unavailable (paused or circuit open)"
                db.commit()
                continue
            db.commit()
            results.append(self.run_task(db, task))
        return results

    # -- recovery ---------------------------------------------------------- #
    def recover_stale(self, db: Session, older_than_minutes: int = 15) -> int:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=older_than_minutes)
        stale = db.execute(select(TaskRecord).where(TaskRecord.status == "running")).scalars().all()
        recovered = 0
        for task in stale:
            started = task.started_at
            if started is None:
                continue
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            if started < cutoff:
                task.status = "queued"
                task.error = "recovered after a stale run"
                db.flush()
                recovered += 1
        if recovered:
            db.commit()
        return recovered

    def close_circuits(self, db: Session) -> int:
        from ..models import AgentRecord

        now = datetime.now(timezone.utc)
        closed = 0
        for agent in db.execute(select(AgentRecord)).scalars().all():
            until = agent.circuit_open_until
            if until is None:
                continue
            if until.tzinfo is None:
                until = until.replace(tzinfo=timezone.utc)
            if until <= now and agent.status == "paused":
                agent.status = "active"
                agent.circuit_open_until = None
                agent.consecutive_failures = 0
                closed += 1
        if closed:
            db.commit()
        return closed


_orchestrator: Orchestrator | None = None


def get_orchestrator(settings: Settings | None = None) -> Orchestrator:
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = Orchestrator(settings)
    return _orchestrator


def reset_orchestrator() -> None:
    global _orchestrator
    _orchestrator = None
