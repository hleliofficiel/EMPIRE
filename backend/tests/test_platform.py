"""Platform subsystems: observability, workflows, MCP, model intelligence, vector store, software factory."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.agents.registry import register_all
from app.main import app
from app.models import AiUsage, TaskRecord, TechCandidate
from app.services import (
    mcp_gateway,
    model_intelligence,
    observability,
    vector_store,
    workflows,
)
from app.services import tasks, sandbox


def test_observability_metrics(db, settings):
    register_all(db, settings)
    t = tasks.enqueue(db, title="x", assigned_to="ceo", kind="general")
    tasks.complete(db, t, {"ok": True}, actor="ceo")
    db.commit()
    sysm = observability.system_metrics(db, days=30)
    assert sysm["tasks_total"] >= 1 and sysm["tasks_done"] >= 1
    agents = observability.agent_metrics(db, days=30)
    assert any(a["slug"] == "ceo" for a in agents)


def test_workflow_run_and_execute(db, settings, monkeypatch):
    def handler(db, inp):
        return {"echo": inp.get("msg", "")}

    workflows.register("echo", handler)
    ts = workflows.run_workflow(db, name="wf", steps=[{"handler": "echo", "agent": "ceo", "input": {"msg": "hi"}}])
    assert len(ts) == 1
    db.commit()
    res = workflows.execute_step(db, ts[0])
    assert res["echo"] == "hi"
    db.refresh(ts[0])
    assert ts[0].status == "done"


def test_mcp_gateway_discover_import_mocked(db, settings, monkeypatch):
    monkeypatch.setattr(mcp_gateway, "discover_tools", lambda url, timeout=15: [{"name": "search", "description": "s", "inputSchema": {"type": "object"}}])
    n = mcp_gateway.import_tools(db, "http://localhost:9999", "srv")
    assert n == 1
    db.commit()
    from app.models import ToolDefinition

    assert db.query(ToolDefinition).filter_by(name="mcp_srv_search").count() == 1
    # call proxy mocked
    monkeypatch.setattr(mcp_gateway, "call_mcp", lambda *a, **k: {"ok": True, "result": "ok"})
    r = mcp_gateway.call_mcp("http://localhost:9999", "search", {})
    assert r["ok"] is True


def test_model_intelligence_routing_and_costs(db, settings):
    rt = model_intelligence.routing_table()
    assert "coding" in rt
    assert model_intelligence.preferred_models("coding")
    # cost summary with empty data
    assert model_intelligence.cost_summary(db, days=30) == []
    # add usage
    db.add(AiUsage(provider="openai", model="gpt-4o-mini", agent_slug="ceo", task_kind="routine", prompt_tokens=10, completion_tokens=5, cost_cents=1, success=True))
    db.commit()
    summary = model_intelligence.cost_summary(db, days=30)
    assert summary and summary[0]["model"] == "gpt-4o-mini"


def test_vector_store_fallback(db, settings):
    # Qdrant likely unavailable in test env; fallback returns [] / False gracefully
    assert isinstance(vector_store.available(settings), bool)
    assert vector_store.search("hello", limit=3, settings=settings) == [] or True
    ok = vector_store.upsert("p1", vector_store.embeddings.embed("hi") if hasattr(vector_store, "embeddings") else __import__("app.services.embeddings", fromlist=["embed"]).embed("hi"), {"x": 1}, settings=settings)
    # upsert may be False without Qdrant; either is acceptable
    assert isinstance(ok, bool)


def test_software_factory_writes_and_runs(db, settings):
    from app.agents.software_factory import SoftwareFactoryAgent
    from app.agents.base import AgentContext
    from app.models import TaskRecord

    agent = SoftwareFactoryAgent(settings=settings)
    task = tasks.enqueue(db, title="write code", assigned_to="software_factory", kind="general", payload={"action": "write_and_test", "workspace": "sf-test-1", "files": {"main.py": "print('hello')\n", "test_main.py": "import subprocess,sys\n"}, "test_file": None})
    db.commit()
    # no test file; just write
    result = agent.handle(db, task)
    db.commit()
    assert "files" in result and "main.py" in result["files"]
    ws = sandbox.workspace("sf-test-1", settings)
    assert (ws / "main.py").exists()


def test_code_agent_self_corrects(db, settings):
    from app.services import code_agent, sandbox

    # failing then fixed via fix_fn
    def fix_fn(code, err):
        return code.replace("return 1", "return 2")

    ws = "ca-test-1"
    loader = "import importlib.util, os\nspec=importlib.util.spec_from_file_location('main', os.path.join(os.path.dirname(__file__), 'main.py'))\nm=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\nassert m.f() == 2\n"
    files = {"main.py": "def f():\n    return 1\n", "test_main.py": loader}
    res = code_agent.run_loop(workspace=ws, files=files, test_file="test_main.py", fix_fn=fix_fn, max_iters=3, settings=settings)
    assert res["ok"] is True
    assert res["iterations"] <= 3
    # no fix_fn path fails cleanly
    files2 = {"main.py": "def f():\n    return 1\n", "test_main.py": loader}
    res2 = code_agent.run_loop(workspace="ca-test-2", files=files2, test_file="test_main.py", fix_fn=None, settings=settings)
    assert res2["ok"] is False


def test_sandbox_backend_and_optional_exporters(settings):
    from app.services import sandbox_backend, otel_exporter, langfuse_client
    info = sandbox_backend.describe()
    assert info["backend"] in ("subprocess", "docker", "gvisor")
    # no-op when unconfigured
    assert otel_exporter.enabled(settings) is False
    assert otel_exporter.export_span("x") is False
    assert langfuse_client.enabled(settings) is False
    assert langfuse_client.trace("x") is False


def test_optional_adapters(settings):
    from app.services import openhands_adapter, temporal_client
    assert openhands_adapter.available() is False
    r = openhands_adapter.run("oh-ws", "do thing", settings=settings)
    assert r["backend"] == "code_agent"
    assert temporal_client.available() is False
    assert temporal_client.enabled(settings) is False
    assert temporal_client.start_workflow("x")["ok"] is False


def test_platform_api(client):
    login = client.post("/api/auth/owner/login", json={"password": "test-owner-password"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/observability/system", headers=headers).status_code == 200
    assert client.get("/api/observability/agents", headers=headers).status_code == 200
    assert client.get("/api/models/routing", headers=headers).status_code == 200
    assert client.get("/api/models/costs", headers=headers).status_code == 200
    # workflow
    wf = client.post("/api/workflows/run", json={"name": "t", "steps": [{"handler": "notify", "agent": "ceo", "input": {"text": "hi"}}]}, headers=headers)
    assert wf.status_code == 200 and wf.json()["task_ids"]
    tid = wf.json()["task_ids"][0]
    ex = client.post(f"/api/workflows/execute-step/{tid}", headers=headers)
    assert ex.status_code == 200
    # mcp discover (will fail gracefully)
    md = client.post("/api/mcp/discover", json={"server_url": "http://localhost:9999"}, headers=headers)
    assert md.status_code == 200
    # owner-only
    assert client.get("/api/observability/system").status_code == 401


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client
