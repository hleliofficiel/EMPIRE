"""Agent behaviour, delegation, retries, circuit breakers and permissions."""
from __future__ import annotations

import json

import pytest

from app.agents.base import PermissionDenied
from app.agents.registry import build_agent, register_all
from app.config import get_settings
from app.db import get_session_factory
from app.models import (
    AgentMessage,
    AgentRecord,
    Opportunity,
    OwnerRequest,
    Product,
    Project,
    ServiceRequirement,
    TaskRecord,
)
from app.services import memory, owner_requests, tasks
from app.services.orchestrator import Orchestrator


def _run_next(db, orchestrator: Orchestrator, agent: str = "research"):
    task = tasks.claim_next(db, agent, orchestrator.settings)
    assert task is not None
    db.commit()
    return orchestrator.run_task(db, task), task


def test_all_eleven_agents_are_registered(db, settings):
    agents = register_all(db, settings)
    db.commit()
    assert len(agents) == 11
    slugs = {a.slug for a in agents}
    assert slugs == {
        "ceo", "research", "strategy", "developer", "product",
        "marketing", "sales", "support", "finance", "risk",
        "software_factory",
    }
    for agent in agents:
        assert agent.permissions
        assert agent.status == "active"


def test_delegation_records_message_and_deduplicates(db, settings):
    register_all(db, settings)
    first = tasks.delegate(
        db, sender="ceo", recipient="research", title="Find niches", kind="discover_opportunities",
        dedupe_key="discovery:test",
    )
    second = tasks.delegate(
        db, sender="ceo", recipient="research", title="Find niches", kind="discover_opportunities",
        dedupe_key="discovery:test",
    )
    db.commit()
    assert first.id == second.id
    messages = db.query(AgentMessage).filter(AgentMessage.kind == "delegation").all()
    assert len(messages) == 2  # a message per delegation call, one task


def test_priority_order_and_retry_policy(db, settings):
    register_all(db, settings)
    low = tasks.enqueue(db, title="low", assigned_to="finance", priority=8)
    high = tasks.enqueue(db, title="high", assigned_to="finance", priority=1, max_attempts=2)
    db.commit()

    claimed = tasks.claim_next(db, "finance", settings)
    assert claimed.id == high.id
    tasks.fail(db, claimed, "boom", settings)
    db.commit()
    assert claimed.status == "queued"  # retry because attempts < max_attempts
    assert claimed.attempts == 1

    claimed_again = tasks.claim_next(db, "finance", settings)
    assert claimed_again.id == high.id
    tasks.fail(db, claimed_again, "boom again", settings)
    db.commit()
    assert claimed_again.status == "failed"
    assert claimed_again.attempts == 2
    assert low.status == "queued"


def test_circuit_breaker_pauses_agent(db):
    strict = get_settings().model_copy(update={"circuit_breaker_threshold": 2})
    register_all(db, strict)
    task = tasks.enqueue(db, title="x", assigned_to="sales", max_attempts=5)
    db.commit()

    claimed = tasks.claim_next(db, "sales", strict)
    tasks.fail(db, claimed, "error one", strict)
    claimed.status = "queued"
    claimed.attempts = 0
    db.flush()
    tasks.fail(db, claimed, "error two", strict)
    db.commit()

    agent = db.query(AgentRecord).filter_by(slug="sales").one()
    assert agent.status == "paused"
    assert agent.circuit_open_until is not None
    assert tasks.claim_next(db, "sales", strict) is None


def test_memory_persists_across_sessions(db, settings):
    memory.remember(db, "ceo", "goal", {"target": 1000}, scope="long_term", importance=5)
    db.commit()

    factory = get_session_factory(settings)
    other = factory()
    try:
        assert memory.recall(other, "ceo", "goal") == {"target": 1000}
        assert "goal" in memory.recall_all(other, "ceo")
    finally:
        other.close()


def test_agents_cannot_use_permissions_they_do_not_have():
    finance = build_agent("finance")
    with pytest.raises(PermissionDenied):
        finance.require("create_project")
    with pytest.raises(PermissionDenied):
        finance.require("run_sandbox")
    finance.require("read_finance")
    ceo = build_agent("ceo")
    ceo.require("delegate")


def test_market_research_discovers_evidence_backed_opportunity(db, settings, fake_search):
    register_all(db, settings)
    orchestrator = Orchestrator(settings, search_provider=fake_search)
    tasks.enqueue(db, title="Discover", assigned_to="research", kind="discover_opportunities")
    db.commit()

    result, task = _run_next(db, orchestrator, "research")
    assert result["ok"], result
    assert task.status == "done"

    opportunities = db.query(Opportunity).all()
    assert len(opportunities) == 1
    opportunity = opportunities[0]
    sources = json.loads(opportunity.sources)
    assert len(sources) == 3
    assert all(url.startswith("https://example.com") for url in sources)
    assert opportunity.demand_score > 0
    assert opportunity.status == "discovered"


def test_strategy_selects_best_and_requests_owner_approval(db, settings, fake_search):
    register_all(db, settings)
    orchestrator = Orchestrator(settings, search_provider=fake_search)
    tasks.enqueue(db, title="Discover", assigned_to="research", kind="discover_opportunities")
    db.commit()
    _run_next(db, orchestrator, "research")

    tasks.enqueue(db, title="Evaluate", assigned_to="strategy", kind="evaluate_opportunities")
    db.commit()
    result, task = _run_next(db, orchestrator, "strategy")
    assert result["ok"], result

    opportunity = db.query(Opportunity).one()
    project = db.query(Project).one()
    assert opportunity.status in ("selected", "rejected")
    if project:
        assert project.opportunity_id == opportunity.id
        requests = db.query(OwnerRequest).filter(OwnerRequest.status == "pending").all()
        assert any("Project approval" in r.service for r in requests)
        product_task = (
            db.query(TaskRecord).filter(TaskRecord.kind == "define_product", TaskRecord.status == "queued").first()
        )
        assert product_task is not None


def test_missing_search_provider_creates_owner_request_and_blocks(db, settings):
    register_all(db, settings)
    orchestrator = Orchestrator(settings, search_provider=None)
    tasks.enqueue(db, title="Discover", assigned_to="research", kind="discover_opportunities")
    db.commit()

    result, task = _run_next(db, orchestrator, "research")
    assert result["blocked"]
    assert task.status == "blocked"
    assert db.query(Opportunity).count() == 0
    requirement = db.query(ServiceRequirement).filter_by(category="search_api").one()
    assert requirement.status == "owner_action"
    request = db.query(OwnerRequest).filter(OwnerRequest.status == "pending").one()
    assert request.task_id == task.id

    owner_requests.resolve(db, request.reference, approve=True)
    db.commit()
    db.refresh(task)
    assert task.status == "queued"


def test_developer_builds_and_tests_site_in_sandbox(db, settings):
    from pathlib import Path

    register_all(db, settings)
    project = Project(name="Invoice Tool", slug="invoice-tool", status="approved", budget_cents=0)
    db.add(project)
    db.flush()
    product = Product(
        slug="invoice-tool",
        name="Invoice Tool",
        description="Simple invoicing for small teams.",
        price_cents=2900,
        currency="USD",
        project_id=project.id,
        status="draft",
    )
    db.add(product)
    db.commit()

    orchestrator = Orchestrator(settings)
    tasks.enqueue(
        db, title="Build", assigned_to="developer", kind="build_prototype",
        payload={"product_id": product.id, "project_id": project.id},
    )
    db.commit()

    result, task = _run_next(db, orchestrator, "developer")
    assert result["ok"], result
    assert result["result"]["test_passed"] is True
    workspace = Path(result["result"]["workspace"])
    assert (workspace / "index.html").exists()
    assert "Invoice Tool" in (workspace / "index.html").read_text()
    db.refresh(product)
    assert product.delivery_url.startswith("/api/sites/")


def test_support_escalates_without_ai(db, settings):
    register_all(db, settings)
    orchestrator = Orchestrator(settings)
    tasks.enqueue(
        db, title="Ticket", assigned_to="support", kind="answer_ticket",
        payload={"question": "Where is my delivery for order ORD-1?"},
    )
    db.commit()
    result, task = _run_next(db, orchestrator, "support")
    assert result["ok"], result
    assert "escalated" in result["result"]["answer"].lower()
    assert result["result"]["escalated_task"] is not None
