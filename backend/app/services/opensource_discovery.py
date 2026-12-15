"""Open-source ecosystem discovery and evaluation.

Searches public sources (GitHub by default) for candidate projects, stores
them in the tech inventory, and evaluates basic metadata. Network calls are
isolated behind `search_github` so tests can mock them.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import TechCandidate

GITHUB_SEARCH = "https://api.github.com/search/repositories"

CATEGORIES = [
    "autonomous ai agent framework",
    "multi-agent orchestration",
    "browser automation playwright",
    "mcp server",
    "workflow automation",
    "vector database memory",
    "code sandbox",
    "agent observability",
]


def search_github(query: str, *, limit: int = 10, token: str = "") -> list[dict]:
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        resp = httpx.get(
            GITHUB_SEARCH,
            params={"q": query, "sort": "stars", "order": "desc", "per_page": min(limit, 30)},
            headers=headers,
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception:  # noqa: BLE001
        return []
    out = []
    for item in data.get("items", [])[:limit]:
        out.append(
            {
                "name": item.get("name", ""),
                "repo_url": item.get("html_url", ""),
                "description": item.get("description") or "",
                "stars": int(item.get("stargazers_count") or 0),
                "license": (item.get("license") or {}).get("spdx_id", "") or "",
                "last_commit_at": item.get("pushed_at", ""),
                "version": "",
            }
        )
    return out


def discover(db: Session, *, settings: Settings | None = None, categories: list[str] | None = None, limit_per: int = 5) -> list[TechCandidate]:
    settings = settings or get_settings()
    cats = categories or CATEGORIES
    created: list[TechCandidate] = []
    for cat in cats:
        for item in search_github(cat, limit=limit_per):
            existing = db.execute(select(TechCandidate).where(TechCandidate.repo_url == item["repo_url"])).scalar_one_or_none()
            if existing is not None:
                continue
            cand = TechCandidate(
                name=item["name"][:200],
                source="github",
                repo_url=item["repo_url"][:600],
                category=cat[:80],
                license=item["license"][:120],
                stars=item["stars"],
                last_commit_at=item["last_commit_at"][:40],
                description=item["description"][:2000],
                state="DISCOVERED",
                version=item["version"][:80],
            )
            db.add(cand)
            db.flush()
            created.append(cand)
    db.commit()
    return created


def evaluate(db: Session, candidate: TechCandidate) -> TechCandidate:
    """Basic evaluation: license safety, maintenance, stars. Sets state."""
    notes = []
    lic = (candidate.license or "").upper()
    safe_licenses = {"MIT", "APACHE-2.0", "BSD-2-CLAUSE", "BSD-3-CLAUSE", "ISC", "MPL-2.0"}
    if lic and lic not in safe_licenses:
        notes.append(f"license {lic} may have restrictions")
    if candidate.stars < 50:
        notes.append("low community adoption")
    # maintenance: last commit within 12 months
    try:
        dt = datetime.fromisoformat(candidate.last_commit_at.replace("Z", "+00:00"))
        if (datetime.now(timezone.utc) - dt).days > 365:
            notes.append("not recently maintained")
    except ValueError:
        pass
    candidate.security_notes = "; ".join(notes)
    if notes:
        candidate.state = "UNDER_REVIEW"
    else:
        candidate.state = "APPROVED"
    db.flush()
    return candidate


def evaluate_all(db: Session) -> int:
    n = 0
    for c in db.execute(select(TechCandidate).where(TechCandidate.state == "DISCOVERED")).scalars():
        evaluate(db, c)
        n += 1
    db.commit()
    return n


def set_state(db: Session, candidate_id: int, state: str, notes: str = "") -> TechCandidate | None:
    c = db.get(TechCandidate, candidate_id)
    if c is None:
        return None
    c.state = state
    if notes:
        c.integration_notes = notes
    db.flush()
    db.commit()
    return c


def inventory(db: Session) -> dict:
    from sqlalchemy import func

    rows = db.execute(select(TechCandidate)).scalars().all()
    by_state: dict[str, int] = {}
    for r in rows:
        by_state[r.state] = by_state.get(r.state, 0) + 1
    return {"total": len(rows), "by_state": by_state, "categories": sorted({r.category for r in rows})}
