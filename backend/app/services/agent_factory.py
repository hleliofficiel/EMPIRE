"""Dynamic specialist agents.

The CEO (or owner) can spawn a specialist agent with a role, system prompt
and tool subset. Specialists run as BaseAgent instances and share the
memory/knowledge graph, giving the team elastic capacity.
"""
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents.base import BaseAgent
from ..models import SpecialistAgent
from . import memory_cortex


class Specialist(BaseAgent):
    slug: str = "specialist"
    name: str = "Specialist"
    title: str = "Specialist"
    mission: str = ""
    permissions: list[str] = ["read", "browse"]
    skills: list[str] = []
    tools: list[str] = []

    def __init__(self, spec: SpecialistAgent, settings=None, search_provider=None, ai_manager=None, sender=None):
        super().__init__(settings=settings, search_provider=search_provider, ai_manager=ai_manager, sender=sender)
        self.spec = spec
        self.slug = spec.slug
        self.name = spec.name
        self.title = spec.role
        self.mission = spec.system_prompt[:500]
        try:
            self.tools = list(json.loads(spec.tools or "[]"))
        except json.JSONDecodeError:
            self.tools = []

    def handle(self, db: Session, task: TaskRecord) -> dict:
        # default: use AI with role prompt + memory context
        ctx = memory_cortex.build_context(db, agent_slug=self.slug, task_title=task.title, task_description=task.description)
        system = self.spec.system_prompt or f"You are {self.name}, a specialist. Mission: {self.mission}"
        system += "\n\n" + memory_cortex.context_text(ctx)
        user = f"Task: {task.title}\n{task.description}"
        text, ok = self.ask_ai(db, system=system, user=user, task_kind="specialist", max_tokens=600)
        memory_cortex.record_episode(db, agent_slug=self.slug, title=task.title, content=text or "(no output)", kind="task", task_id=task.id, outcome="success" if ok else "partial", importance=2)
        return {"ok": ok, "output": text, "agent": self.slug}


def spawn(
    db: Session,
    *,
    slug: str,
    name: str,
    role: str = "specialist",
    system_prompt: str = "",
    tools: list[str] | None = None,
    parent_slug: str = "ceo",
) -> SpecialistAgent:
    existing = db.execute(select(SpecialistAgent).where(SpecialistAgent.slug == slug)).scalar_one_or_none()
    if existing is not None:
        return existing
    spec = SpecialistAgent(
        slug=slug[:80],
        name=name[:160],
        role=role[:120],
        system_prompt=system_prompt[:4000],
        tools=json.dumps(tools or [], ensure_ascii=False),
        parent_slug=parent_slug,
        status="active",
    )
    db.add(spec)
    db.flush()
    return spec


def instantiate(spec: SpecialistAgent, settings=None, search_provider=None, ai_manager=None, sender=None) -> Specialist:
    return Specialist(spec, settings=settings, search_provider=search_provider, ai_manager=ai_manager, sender=sender)


def list_specialists(db: Session) -> list[SpecialistAgent]:
    return list(db.execute(select(SpecialistAgent).order_by(SpecialistAgent.id.desc())).scalars())
