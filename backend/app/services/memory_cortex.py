"""Human-like layered memory for agents.

Layers:
- Episodic: what happened (events, tasks, observations).
- Semantic: durable facts (subject-predicate-object).
- Procedural: reusable skills/recipes.
- Working: short-term scratchpad (already in memory.py).

Nothing is ever deleted from long-term layers; old episodes are consolidated
into facts, and recall ranks by relevance (semantic similarity + recency +
importance + use count) so important things are never forgotten.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import MemoryEpisode, MemoryFact, MemorySkill, AgentMemory, Entity, EntityRelation
from . import audit, embeddings, memory

CONSOLIDATE_AFTER_DAYS = 14
EPISODIC_CAP_PER_AGENT = 500


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# --------------------------------------------------------------------------- #
# Episodic
# --------------------------------------------------------------------------- #
def record_episode(
    db: Session,
    *,
    agent_slug: str,
    title: str,
    content: str,
    kind: str = "task",
    task_id: int | None = None,
    outcome: str = "unknown",
    importance: int = 1,
    tags: str = "",
) -> MemoryEpisode:
    ep = MemoryEpisode(
        agent_slug=agent_slug,
        task_id=task_id,
        kind=kind,
        title=title[:300],
        content=content[:8000],
        outcome=outcome,
        importance=importance,
        tags=tags[:300],
        embedding=embeddings.to_json(embeddings.embed(f"{title} {content}")),
    )
    db.add(ep)
    db.flush()
    audit.record(db, actor=agent_slug, action="memory.episode", entity="memory_episode", entity_id=ep.id, data={"kind": kind, "outcome": outcome})
    try:
        from . import vector_store

        vector_store.upsert(f"ep:{ep.id}", embeddings.embed(f"{title} {content}"), {"type": "episode", "agent": agent_slug, "title": title, "outcome": outcome})
    except Exception:  # noqa: BLE001
        pass
    return ep


def recall_episodes(db: Session, *, agent_slug: str, query: str, limit: int = 8, include_shared: bool = True) -> list[MemoryEpisode]:
    qvec = embeddings.embed(query)
    rows = list(db.execute(select(MemoryEpisode).where(MemoryEpisode.agent_slug == agent_slug)).scalars())
    if include_shared and agent_slug != "shared":
        rows += list(db.execute(select(MemoryEpisode).where(MemoryEpisode.agent_slug == "shared")).scalars())
    scored = []
    for r in rows:
        sim = embeddings.cosine(qvec, embeddings.from_json(r.embedding))
        age_days = (_now() - _aware(r.created_at)).days if _aware(r.created_at) else 0
        recency = 1.0 / (1.0 + age_days / 30.0)
        score = sim * 0.5 + recency * 0.2 + (r.importance / 5.0) * 0.3
        scored.append((score, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    for _, r in scored[:limit]:
        pass
    return [r for _, r in scored[:limit]]


# --------------------------------------------------------------------------- #
# Semantic facts
# --------------------------------------------------------------------------- #
def learn_fact(
    db: Session,
    *,
    agent_slug: str = "shared",
    subject: str,
    predicate: str,
    obj: str,
    confidence: float = 1.0,
    importance: int = 1,
    source_episode_id: int | None = None,
) -> MemoryFact:
    # upsert by (agent, subject, predicate)
    existing = db.execute(
        select(MemoryFact).where(
            MemoryFact.agent_slug == agent_slug,
            MemoryFact.subject == subject,
            MemoryFact.predicate == predicate,
        )
    ).scalar_one_or_none()
    text = f"{subject} {predicate} {obj}"
    if existing is None:
        fact = MemoryFact(
            agent_slug=agent_slug,
            subject=subject[:200],
            predicate=predicate[:120],
            object=obj[:4000],
            confidence=confidence,
            importance=importance,
            source_episode_id=source_episode_id,
            embedding=embeddings.to_json(embeddings.embed(text)),
        )
        db.add(fact)
        db.flush()
        try:
            from . import vector_store

            vector_store.upsert(f"fact:{fact.id}", embeddings.embed(text), {"type": "fact", "agent": agent_slug, "subject": subject, "predicate": predicate})
        except Exception:  # noqa: BLE001
            pass
        return fact
    existing.object = obj[:4000]
    existing.confidence = max(existing.confidence, confidence)
    existing.importance = max(existing.importance, importance)
    existing.embedding = embeddings.to_json(embeddings.embed(text))
    db.flush()
    try:
        from . import vector_store

        vector_store.upsert(f"fact:{existing.id}", embeddings.embed(text), {"type": "fact", "agent": agent_slug, "subject": subject, "predicate": predicate})
    except Exception:  # noqa: BLE001
        pass
    return existing


def recall_facts(db: Session, *, agent_slug: str, query: str, limit: int = 10, include_shared: bool = True) -> list[MemoryFact]:
    qvec = embeddings.embed(query)
    slugs = [agent_slug]
    if include_shared and agent_slug != "shared":
        slugs.append("shared")
    rows = []
    for s in slugs:
        rows += list(db.execute(select(MemoryFact).where(MemoryFact.agent_slug == s)).scalars())
    scored = []
    for r in rows:
        sim = embeddings.cosine(qvec, embeddings.from_json(r.embedding))
        usage = min(r.use_count / 10.0, 1.0)
        score = sim * 0.55 + (r.importance / 5.0) * 0.25 + (r.confidence) * 0.1 + usage * 0.1
        scored.append((score, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    out = [r for _, r in scored[:limit]]
    for r in out:
        r.use_count += 1
        r.last_used_at = _now()
    db.flush()
    return out


def forget_fact(db: Session, fact_id: int) -> bool:
    # Long-term facts are never hard-deleted; mark low confidence instead.
    fact = db.get(MemoryFact, fact_id)
    if fact is None:
        return False
    fact.confidence = 0.0
    fact.importance = 0
    db.flush()
    return True


# --------------------------------------------------------------------------- #
# Procedural skills
# --------------------------------------------------------------------------- #
def learn_skill(
    db: Session,
    *,
    agent_slug: str,
    name: str,
    description: str = "",
    steps: list[str] | None = None,
    tags: str = "",
) -> MemorySkill:
    existing = db.execute(
        select(MemorySkill).where(MemorySkill.agent_slug == agent_slug, MemorySkill.name == name)
    ).scalar_one_or_none()
    if existing is None:
        sk = MemorySkill(
            agent_slug=agent_slug,
            name=name[:160],
            description=description[:4000],
            steps=json.dumps(steps or [], ensure_ascii=False),
            tags=tags[:300],
        )
        db.add(sk)
        db.flush()
        return sk
    existing.description = description[:4000] or existing.description
    if steps:
        existing.steps = json.dumps(steps, ensure_ascii=False)
    db.flush()
    return existing


def find_skills(db: Session, *, agent_slug: str, query: str = "", limit: int = 10) -> list[MemorySkill]:
    rows = list(db.execute(select(MemorySkill).where(MemorySkill.agent_slug == agent_slug)).scalars())
    if not query:
        return sorted(rows, key=lambda r: (r.success_rate, r.use_count), reverse=True)[:limit]
    qvec = embeddings.embed(query)
    scored = []
    for r in rows:
        sim = embeddings.cosine(qvec, embeddings.embed(f"{r.name} {r.description} {' '.join(json.loads(r.steps or '[]'))}"))
        scored.append((sim + r.success_rate * 0.3, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [r for _, r in scored[:limit]]


def record_skill_use(db: Session, skill: MemorySkill, success: bool) -> None:
    skill.use_count += 1
    # running average
    prev = skill.success_rate
    n = skill.use_count
    skill.success_rate = round(prev + (1.0 if success else 0.0 - prev) / n, 3) if n else (1.0 if success else 0.0)
    db.flush()


# --------------------------------------------------------------------------- #
# Context building: human-like awareness before acting
# --------------------------------------------------------------------------- #
def build_context(db: Session, *, agent_slug: str, task_title: str, task_description: str = "", limit: int = 6) -> dict[str, Any]:
    query = f"{task_title} {task_description}"
    episodes = recall_episodes(db, agent_slug=agent_slug, query=query, limit=limit)
    facts = recall_facts(db, agent_slug=agent_slug, query=query, limit=limit)
    skills = find_skills(db, agent_slug=agent_slug, query=query, limit=4)
    # working memory from legacy store
    working = memory.recall_all(db, agent_slug, scope="short_term")
    return {
        "episodes": [{"id": e.id, "title": e.title, "outcome": e.outcome, "content": e.content[:500]} for e in episodes],
        "facts": [{"id": f.id, "subject": f.subject, "predicate": f.predicate, "object": f.object, "confidence": f.confidence} for f in facts],
        "skills": [{"id": s.id, "name": s.name, "description": s.description, "success_rate": s.success_rate} for s in skills],
        "working": working,
    }


def context_text(ctx: dict[str, Any]) -> str:
    parts = []
    if ctx.get("facts"):
        parts.append("Known facts:\n" + "\n".join(f"- {f['subject']} {f['predicate']} {f['object']}" for f in ctx["facts"]))
    if ctx.get("episodes"):
        parts.append("Past experiences:\n" + "\n".join(f"- [{e['outcome']}] {e['title']}: {e['content'][:200]}" for e in ctx["episodes"]))
    if ctx.get("skills"):
        parts.append("Skills:\n" + "\n".join(f"- {s['name']}: {s['description']}" for s in ctx["skills"]))
    if ctx.get("working"):
        parts.append("Working memory:\n" + "\n".join(f"- {k}: {v}" for k, v in list(ctx["working"].items())[:10]))
    return "\n\n".join(parts)


# --------------------------------------------------------------------------- #
# Consolidation: never forget, but compress
# --------------------------------------------------------------------------- #
def consolidate(db: Session, *, agent_slug: str | None = None, older_than_days: int = CONSOLIDATE_AFTER_DAYS) -> dict:
    cutoff = _now() - timedelta(days=older_than_days)
    stmt = select(MemoryEpisode).where(MemoryEpisode.consolidated.is_(False))
    if agent_slug:
        stmt = stmt.where(MemoryEpisode.agent_slug == agent_slug)
    episodes = [e for e in db.execute(stmt).scalars() if _aware(e.created_at) and _aware(e.created_at) < cutoff]
    consolidated = 0
    for ep in episodes:
        # derive a simple fact from the episode title/outcome
        learn_fact(
            db,
            agent_slug=ep.agent_slug,
            subject=ep.agent_slug,
            predicate="experienced",
            obj=f"{ep.title} -> {ep.outcome}: {ep.content[:300]}",
            confidence=0.7,
            importance=ep.importance,
            source_episode_id=ep.id,
        )
        ep.consolidated = True
        consolidated += 1
    db.flush()
    return {"consolidated": consolidated, "candidates": len(episodes)}


def stats(db: Session, *, agent_slug: str | None = None) -> dict:
    def _count(model, **kw):
        stmt = select(model)
        for k, v in kw.items():
            stmt = stmt.where(getattr(model, k) == v)
        return len(list(db.execute(stmt).scalars()))
    if agent_slug:
        return {
            "episodes": _count(MemoryEpisode, agent_slug=agent_slug),
            "facts": _count(MemoryFact, agent_slug=agent_slug),
            "skills": _count(MemorySkill, agent_slug=agent_slug),
        }
    return {
        "episodes": _count(MemoryEpisode),
        "facts": _count(MemoryFact),
        "skills": _count(MemorySkill),
        "entities": _count(Entity),
        "relations": _count(EntityRelation),
    }
