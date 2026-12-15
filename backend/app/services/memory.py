"""Persistent agent memory and the shared knowledge base.

Memory lives in the database, so it survives restarts and container rebuilds.
Short-term memory is trimmed per agent; long-term memory is not.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from ..models import AgentMemory, KnowledgeItem

SHORT_TERM_TTL = timedelta(days=7)
SHORT_TERM_MAX_ITEMS = 40


def remember(
    db: Session,
    agent_slug: str,
    key: str,
    value,
    scope: str = "long_term",
    importance: int = 1,
) -> AgentMemory:
    serialized = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    row = db.execute(
        select(AgentMemory).where(
            AgentMemory.agent_slug == agent_slug, AgentMemory.scope == scope, AgentMemory.key == key
        )
    ).scalar_one_or_none()
    if row is None:
        row = AgentMemory(agent_slug=agent_slug, scope=scope, key=key, value=serialized, importance=importance)
        db.add(row)
    else:
        row.value = serialized
        row.importance = importance
    db.flush()
    if scope == "short_term":
        _trim_short_term(db, agent_slug)
    return row


def recall(db: Session, agent_slug: str, key: str, scope: str = "long_term", default=None):
    row = db.execute(
        select(AgentMemory).where(
            AgentMemory.agent_slug == agent_slug, AgentMemory.scope == scope, AgentMemory.key == key
        )
    ).scalar_one_or_none()
    if row is None:
        return default
    try:
        return json.loads(row.value)
    except json.JSONDecodeError:
        return row.value


def recall_all(db: Session, agent_slug: str, scope: str | None = None) -> dict:
    stmt = select(AgentMemory).where(AgentMemory.agent_slug == agent_slug)
    if scope:
        stmt = stmt.where(AgentMemory.scope == scope)
    rows = db.execute(stmt.order_by(AgentMemory.importance.desc(), AgentMemory.id.desc())).scalars().all()
    result = {}
    for row in rows:
        try:
            result[row.key] = json.loads(row.value)
        except json.JSONDecodeError:
            result[row.key] = row.value
    return result


def search_memory(db: Session, query: str, limit: int = 20) -> list[AgentMemory]:
    like = f"%{query}%"
    return list(
        db.execute(
            select(AgentMemory)
            .where(or_(AgentMemory.key.ilike(like), AgentMemory.value.ilike(like)))
            .order_by(AgentMemory.importance.desc())
            .limit(limit)
        ).scalars()
    )


def _trim_short_term(db: Session, agent_slug: str) -> None:
    rows = db.execute(
        select(AgentMemory)
        .where(AgentMemory.agent_slug == agent_slug, AgentMemory.scope == "short_term")
        .order_by(AgentMemory.updated_at.desc())
    ).scalars().all()
    cutoff = datetime.now(timezone.utc) - SHORT_TERM_TTL

    def _aware(dt: datetime) -> datetime:
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

    stale = [r for r in rows[SHORT_TERM_MAX_ITEMS:] if _aware(r.updated_at) < cutoff]
    for row in stale:
        db.delete(row)
    if stale:
        db.flush()


# --------------------------------------------------------------------------- #
# Knowledge base
# --------------------------------------------------------------------------- #
def add_knowledge(
    db: Session,
    *,
    title: str,
    content: str,
    source_url: str = "",
    tags: str = "",
    author: str = "system",
    project_id: int | None = None,
) -> KnowledgeItem:
    item = KnowledgeItem(
        title=title[:300],
        content=content,
        source_url=source_url[:600],
        tags=tags[:300],
        author=author,
        project_id=project_id,
    )
    db.add(item)
    db.flush()
    return item


def search_knowledge(db: Session, query: str, limit: int = 20) -> list[KnowledgeItem]:
    like = f"%{query}%"
    return list(
        db.execute(
            select(KnowledgeItem)
            .where(
                or_(
                    KnowledgeItem.title.ilike(like),
                    KnowledgeItem.content.ilike(like),
                    KnowledgeItem.tags.ilike(like),
                )
            )
            .order_by(KnowledgeItem.id.desc())
            .limit(limit)
        ).scalars()
    )


def clear_short_term(db: Session, agent_slug: str) -> None:
    db.execute(
        delete(AgentMemory).where(
            AgentMemory.agent_slug == agent_slug, AgentMemory.scope == "short_term"
        )
    )
    db.flush()
