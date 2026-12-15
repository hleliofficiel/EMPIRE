"""Knowledge graph: entities and relations with traversal and search.

Used by agents to remember who/what matters and how things connect.
"""
from __future__ import annotations

import json
from collections import deque
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Entity, EntityRelation


def upsert_entity(
    db: Session,
    *,
    kind: str,
    name: str,
    attributes: dict | None = None,
    agent_slug: str = "shared",
    importance: int = 1,
) -> Entity:
    existing = db.execute(
        select(Entity).where(Entity.kind == kind, Entity.name == name, Entity.agent_slug == agent_slug)
    ).scalar_one_or_none()
    if existing is None:
        ent = Entity(
            kind=kind,
            name=name[:240],
            attributes=json.dumps(attributes or {}, ensure_ascii=False),
            agent_slug=agent_slug,
            importance=importance,
        )
        db.add(ent)
        db.flush()
        return ent
    existing.attributes = json.dumps({**json.loads(existing.attributes or "{}"), **(attributes or {})}, ensure_ascii=False)
    existing.importance = max(existing.importance, importance)
    db.flush()
    return existing


def add_relation(
    db: Session,
    *,
    from_id: int,
    to_id: int,
    relation: str,
    weight: float = 1.0,
    evidence: str = "",
) -> EntityRelation:
    rel = EntityRelation(from_id=from_id, to_id=to_id, relation=relation[:120], weight=weight, evidence=evidence[:2000])
    db.add(rel)
    db.flush()
    return rel


def find_entities(db: Session, *, kind: str | None = None, query: str = "", agent_slug: str | None = None, limit: int = 20) -> list[Entity]:
    stmt = select(Entity)
    if kind:
        stmt = stmt.where(Entity.kind == kind)
    if agent_slug:
        stmt = stmt.where(Entity.agent_slug.in_([agent_slug, "shared"]))
    rows = list(db.execute(stmt).scalars())
    if query:
        q = query.lower()
        rows = [r for r in rows if q in r.name.lower() or q in (r.attributes or "").lower()]
    rows.sort(key=lambda r: r.importance, reverse=True)
    return rows[:limit]


def neighbors(db: Session, entity_id: int, depth: int = 1) -> dict[str, Any]:
    """BFS traversal returning nodes and edges up to depth."""
    visited = {entity_id}
    frontier = deque([entity_id])
    nodes = {entity_id: db.get(Entity, entity_id)}
    edges: list[EntityRelation] = []
    for _ in range(depth):
        next_frontier = deque()
        for nid in frontier:
            rels = list(db.execute(select(EntityRelation).where(
                (EntityRelation.from_id == nid) | (EntityRelation.to_id == nid)
            )).scalars())
            for r in rels:
                edges.append(r)
                other = r.to_id if r.from_id == nid else r.from_id
                if other not in visited:
                    visited.add(other)
                    ent = db.get(Entity, other)
                    if ent is not None:
                        nodes[other] = ent
                        next_frontier.append(other)
        frontier = next_frontier
        if not frontier:
            break
    return {
        "nodes": [{"id": e.id, "kind": e.kind, "name": e.name, "attributes": json.loads(e.attributes or "{}")} for e in nodes.values() if e],
        "edges": [{"from": r.from_id, "to": r.to_id, "relation": r.relation, "weight": r.weight} for r in edges],
    }


def search(db: Session, query: str, limit: int = 20) -> list[Entity]:
    return find_entities(db, query=query, limit=limit)
