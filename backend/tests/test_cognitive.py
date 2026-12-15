"""Cognitive layer: memory, knowledge graph, tools, tracing, approvals, specialists."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.agents.registry import register_all
from app.main import app
from app.models import (
    ApprovalRequest,
    Entity,
    EntityRelation,
    MemoryEpisode,
    MemoryFact,
    MemorySkill,
    SpecialistAgent,
    ToolDefinition,
    ToolInvocation,
    TraceSpan,
)
from app.services import agent_factory, approvals, knowledge_graph, memory_cortex, tool_registry, tracing


def test_layered_memory_records_recalls_and_consolidates(db, settings):
    register_all(db, settings)
    db.commit()

    ep = memory_cortex.record_episode(
        db, agent_slug="research", title="Found demand", content="small teams need invoicing", outcome="success", importance=3
    )
    assert ep.id

    fact = memory_cortex.learn_fact(
        db, agent_slug="research", subject="small teams", predicate="need", obj="invoicing tool", importance=3
    )
    assert fact.id
    # upsert
    fact2 = memory_cortex.learn_fact(db, agent_slug="research", subject="small teams", predicate="need", obj="invoicing tool v2")
    assert fact2.id == fact.id

    skill = memory_cortex.learn_skill(db, agent_slug="research", name="lead_scoring", description="score leads", steps=["collect", "score"])
    assert skill.id
    memory_cortex.record_skill_use(db, skill, True)

    ctx = memory_cortex.build_context(db, agent_slug="research", task_title="invoicing demand", task_description="")
    assert ctx["facts"] and ctx["episodes"] and ctx["skills"]
    assert "Known facts" in memory_cortex.context_text(ctx)

    recalled = memory_cortex.recall_facts(db, agent_slug="research", query="invoicing", limit=5)
    assert recalled and recalled[0].use_count >= 1

    # consolidation moves old episodes into facts
    ep.created_at = ep.created_at.replace(year=ep.created_at.year - 1) if ep.created_at.year > 2000 else ep.created_at
    from datetime import datetime, timezone, timedelta
    ep.created_at = datetime.now(timezone.utc) - timedelta(days=30)
    db.commit()
    out = memory_cortex.consolidate(db, agent_slug="research", older_than_days=14)
    assert out["consolidated"] >= 1
    assert db.query(MemoryEpisode).filter_by(id=ep.id).one().consolidated is True

    stats = memory_cortex.stats(db, agent_slug="research")
    assert stats["episodes"] >= 1 and stats["facts"] >= 1 and stats["skills"] >= 1


def test_memory_never_forgets_low_confidence_not_deleted(db, settings):
    fact = memory_cortex.learn_fact(db, agent_slug="shared", subject="x", predicate="y", obj="z")
    db.commit()
    memory_cortex.forget_fact(db, fact.id)
    db.commit()
    row = db.query(MemoryFact).filter_by(id=fact.id).one()
    assert row is not None and row.confidence == 0.0


def test_knowledge_graph_traversal(db, settings):
    a = knowledge_graph.upsert_entity(db, kind="customer", name="Acme", attributes={"size": "small"})
    b = knowledge_graph.upsert_entity(db, kind="product", name="InvoiceApp")
    c = knowledge_graph.upsert_entity(db, kind="market", name="SMB")
    knowledge_graph.add_relation(db, from_id=a.id, to_id=b.id, relation="buys")
    knowledge_graph.add_relation(db, from_id=b.id, to_id=c.id, relation="targets")
    db.commit()

    ents = knowledge_graph.find_entities(db, kind="customer", query="acme")
    assert len(ents) == 1
    nb = knowledge_graph.neighbors(db, a.id, depth=2)
    names = {n["name"] for n in nb["nodes"]}
    assert {"Acme", "InvoiceApp", "SMB"}.issubset(names)
    assert len(nb["edges"]) >= 2


def test_tool_registry_builtin_and_plugin(db, settings, tmp_path):
    tool_registry.ensure_seeded(db, settings)
    db.commit()
    tools = tool_registry.list_tools(db)
    names = {t.name for t in tools}
    assert {"web_fetch", "calculate", "search_memory", "knowledge_graph_search"}.issubset(names)

    res = tool_registry.call_tool(db, name="calculate", args={"expression": "2+3*4"}, agent_slug="ceo", settings=settings)
    assert res["result"] == 14
    inv = db.query(ToolInvocation).filter_by(tool_name="calculate").one()
    assert inv.ok is True

    # plugin loading
    plugin_dir = settings.data_path / "tools"
    plugin_dir.mkdir(parents=True, exist_ok=True)
    (plugin_dir / "echo.py").write_text(
        "def register(registry):\n"
        "    def handler(args, ctx):\n"
        "        return {'echo': args.get('msg', '')}\n"
        "    registry.add('echo_plugin', 'echo a message', {'type':'object','properties':{'msg':{'type':'string'}}}, handler, open_source=True)\n"
    )
    n = tool_registry.load_plugins(settings, db)
    assert n >= 1
    db.commit()
    out = tool_registry.call_tool(db, name="echo_plugin", args={"msg": "hi"}, agent_slug="ceo", settings=settings)
    assert out["echo"] == "hi"


def test_tracing_spans_and_recent(db, settings):
    tid = tracing.new_trace_id()
    with tracing.span(db, trace_id=tid, name="root", kind="task", agent_slug="ceo") as s:
        child = tracing.start_span(db, trace_id=tid, name="tool", kind="tool", agent_slug="ceo", parent_id=s.id)
        tracing.finish_span(db, child, status="ok")
    db.commit()
    rows = db.query(TraceSpan).filter_by(trace_id=tid).all()
    assert len(rows) == 2
    recent = tracing.recent_traces(db, limit=5)
    assert any(t["trace_id"] == tid for t in recent)


def test_approvals_flow(db, settings):
    apr = approvals.request(db, action="publish_site", requested_by="developer", reason="ready")
    db.commit()
    assert apr.status == "pending"
    assert approvals.pending(db)
    approvals.decide(db, reference=apr.reference, approved=True, decided_by="owner", note="ok")
    db.commit()
    assert approvals.is_approved(db, apr.reference) is True
    assert approvals.get(db, apr.reference).status == "approved"
    # rejected path
    apr2 = approvals.request(db, action="spend", requested_by="finance")
    db.commit()
    approvals.decide(db, reference=apr2.reference, approved=False, decided_by="owner")
    db.commit()
    assert not approvals.is_approved(db, apr2.reference)


def test_specialist_spawn_and_instantiation(db, settings):
    spec = agent_factory.spawn(db, slug="seo_specialist", name="SEO Specialist", role="seo", system_prompt="you are seo", tools=["search_memory"])
    db.commit()
    assert db.query(SpecialistAgent).filter_by(slug="seo_specialist").one()
    agent = agent_factory.instantiate(spec, settings=settings)
    assert agent.slug == "seo_specialist"
    assert agent.tools == ["search_memory"]
    assert agent_factory.list_specialists(db)


def test_cognitive_api(client):
    # re-login helper
    login = client.post("/api/auth/owner/login", json={"password": "test-owner-password"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # memory stats
    assert client.get("/api/memory/stats", headers=headers).status_code == 200

    # learn fact
    r = client.post("/api/memory/facts", json={"agent": "research", "subject": "teams", "predicate": "need", "object": "invoicing"}, headers=headers)
    assert r.status_code == 200 and "id" in r.json()

    # tools list + call
    tools = client.get("/api/tools", headers=headers)
    assert tools.status_code == 200
    assert any(t["name"] == "calculate" for t in tools.json())
    calc = client.post("/api/tools/call", json={"tool": "calculate", "args": {"expression": "7*6"}, "agent": "ceo"}, headers=headers)
    assert calc.status_code == 200 and calc.json()["ok"] is True and calc.json()["result"]["result"] == 42

    # graph
    e = client.post("/api/graph/entities", json={"kind": "customer", "name": "Acme"}, headers=headers)
    assert e.status_code == 200
    eid = e.json()["id"]
    client.post("/api/graph/entities", json={"kind": "product", "name": "App"}, headers=headers)
    assert client.get(f"/api/graph/neighbors/{eid}", headers=headers).status_code == 200

    # traces
    assert client.get("/api/traces", headers=headers).status_code == 200

    # approvals
    apr = client.post("/api/approvals", json={"action": "publish", "requested_by": "dev"}, headers=headers)
    ref = apr.json()["reference"]
    dec = client.post(f"/api/approvals/{ref}/decide", json={"approved": True, "decided_by": "owner"}, headers=headers)
    assert dec.status_code == 200 and dec.json()["status"] == "approved"
    assert client.get("/api/approvals", headers=headers).status_code == 200

    # specialists
    sp = client.post("/api/specialists", json={"slug": "seo_x", "name": "SEO X", "role": "seo"}, headers=headers)
    assert sp.status_code == 200
    assert client.get("/api/specialists", headers=headers).status_code == 200

    # memory consolidate
    assert client.post("/api/memory/consolidate", json={}, headers=headers).status_code == 200

    # owner-only
    assert client.get("/api/memory/stats").status_code == 401


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client
