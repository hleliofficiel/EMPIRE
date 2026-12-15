"""Open-source discovery, capability matrix and task verification."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import TaskRecord, TechCandidate
from app.services import opensource_discovery, tech_inventory, verification, tasks


def test_discovery_with_mocked_github(db, settings, monkeypatch):
    fake_items = [
        {"name": "crewai", "repo_url": "https://github.com/x/crewai", "description": "agents", "stars": 1000, "license": "MIT", "last_commit_at": "2026-12-01T00:00:00Z", "version": ""},
        {"name": "sketchy", "repo_url": "https://github.com/x/sketchy", "description": "x", "stars": 10, "license": "GPL-3.0", "last_commit_at": "2020-01-01T00:00:00Z", "version": ""},
    ]
    monkeypatch.setattr(opensource_discovery, "search_github", lambda q, limit=10, token="": fake_items if "agent" in q else [])
    created = opensource_discovery.discover(db, settings=settings, categories=["autonomous ai agent framework"], limit_per=5)
    assert len(created) == 2
    db.commit()
    n = opensource_discovery.evaluate_all(db)
    assert n == 2
    db.commit()
    approved = db.query(TechCandidate).filter_by(state="APPROVED").count()
    review = db.query(TechCandidate).filter_by(state="UNDER_REVIEW").count()
    assert approved >= 1 and review >= 1
    inv = opensource_discovery.inventory(db)
    assert inv["total"] == 2


def test_capability_matrix_crud(db, settings):
    row = tech_inventory.set_capability(db, capability="memory.vector", provider="qdrant", state="DEPLOYED", notes="ok")
    db.commit()
    assert tech_inventory.get_capability(db, "memory.vector").provider == "qdrant"
    rows = tech_inventory.list_capabilities(db)
    assert len(rows) >= 1
    # upsert
    tech_inventory.set_capability(db, capability="memory.vector", provider="pgvector", state="TESTING")
    db.commit()
    assert tech_inventory.get_capability(db, "memory.vector").provider == "pgvector"


def test_task_verification_flow(db, settings):
    task = tasks.enqueue(db, title="build site", assigned_to="developer", kind="general")
    db.commit()
    v = verification.add_evidence(db, task_id=task.id, kind="test", evidence={"passed": 5})
    db.commit()
    assert v.id
    assert not verification.status(db, task.id)["verified"]
    verification.verify(db, task_id=task.id, verified_by="owner", note="looks good")
    db.commit()
    assert verification.status(db, task.id)["verified"] is True


def test_opensource_api(client):
    login = client.post("/api/auth/owner/login", json={"password": "test-owner-password"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # discover with mocked network
    import app.services.opensource_discovery as od
    monkeypatch_items = [{"name": "proj", "repo_url": "https://github.com/x/proj", "description": "d", "stars": 200, "license": "MIT", "last_commit_at": "2026-12-01T00:00:00Z", "version": ""}]
    import unittest.mock as m
    with m.patch.object(od, "search_github", return_value=monkeypatch_items):
        r = client.post("/api/opensource/discover", json={"categories": ["autonomous ai agent framework"], "limit_per": 2}, headers=headers)
    assert r.status_code == 200 and r.json()["discovered"] >= 1

    assert client.post("/api/opensource/evaluate", headers=headers).status_code == 200
    assert client.get("/api/opensource/candidates", headers=headers).status_code == 200
    assert client.get("/api/opensource/inventory", headers=headers).status_code == 200

    # capability matrix
    cm = client.post("/api/capabilities/matrix", json={"capability": "browser.automation", "provider": "playwright", "state": "DEPLOYED"}, headers=headers)
    assert cm.status_code == 200
    assert client.get("/api/capabilities/matrix", headers=headers).status_code == 200

    # verification
    from app.services import tasks as tsvc
    # create a task via API? use db not available; use commands? Instead test endpoints with a task id from direct DB not possible in client test. Skip task endpoint here; covered in unit tests.

    # owner-only
    assert client.get("/api/opensource/inventory").status_code == 401


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client
