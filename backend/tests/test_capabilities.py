"""Owner Q&A, agent self-development, private browser and website signups."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.agents.registry import build_agent, register_all
from app.main import app
from app.models import (
    BrowserActivity,
    BrowserProfile,
    Improvement,
    OwnerRequest,
    SelfDevelopmentRun,
    TaskRecord,
    WebAccount,
)
from app.services import browser, commands, owner_requests, research, secrets_vault, self_development, tasks
from app.services.orchestrator import Orchestrator


class FakeBrowserEngine:
    name = "fake"
    can_register = True

    def __init__(self):
        self.fields: dict[str, str] = {}

    def read(self, url: str) -> dict:
        return {
            "ok": True,
            "title": "Example page",
            "text": "A public page about billing tools for small teams.",
            "final_url": url,
        }

    def screenshot(self, url: str, path) -> dict:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fake-png")
        return {"ok": True, "path": str(path)}

    def signup(self, url: str, fields: dict[str, str]) -> dict:
        self.fields = fields
        return {"ok": True, "status": "active", "detail": "account created", "final_url": url}


def _allow_public(monkeypatch):
    monkeypatch.setattr(
        research, "_is_public_url", lambda url: not ("127.0.0.1" in url or "localhost" in url or "169.254." in url)
    )


def test_owner_qa_answers_from_live_data_without_ai(db, settings):
    register_all(db, settings)
    db.commit()

    money = commands.handle(db, "/ask how much cash do we have?", settings=settings)
    assert "MONEY" in money and "USD" in money

    agents = commands.handle(db, "how many agents do we have", settings=settings)
    assert "AGENTS" in agents and "ceo" in agents

    snapshot = commands.handle(db, "what is the status", settings=settings)
    assert "STATUS" in snapshot and settings.company_name in snapshot

    assert "/ask" in commands.handle(db, "/ask", settings=settings)

    commands.handle(db, "/language ar", settings=settings)
    arabic = commands.handle(db, "/ask كم عندنا نقد متاح؟", settings=settings)
    assert "المال" in arabic and "USD" in arabic
    commands.handle(db, "/language en", settings=settings)


def test_self_development_reviews_failures_and_proposes_improvements(db, settings):
    register_all(db, settings)
    for index in range(2):
        row = tasks.enqueue(
            db, title=f"Fail {index}", assigned_to="sales", kind="create_quote", max_attempts=1
        )
        row.status = "failed"
        row.error = "customer not found"
    db.commit()

    agent = build_agent("sales", settings=settings)
    result = self_development.review(db, agent, settings)
    db.commit()

    assert result["agent"] == "sales"
    assert result["improvements"]
    run = db.query(SelfDevelopmentRun).filter_by(agent_slug="sales").one()
    assert run.tasks_failed == 2
    assert "create_quote" in run.lessons
    improvement = db.query(Improvement).filter_by(area="sales").first()
    assert improvement is not None and improvement.status == "proposed"
    focus = self_development.agent_focus(db, "sales")
    assert focus and focus["improvement_ids"]


def test_self_develop_task_runs_through_orchestrator(db, settings):
    register_all(db, settings)
    tasks.enqueue(db, title="Self review", assigned_to="developer", kind="self_develop")
    db.commit()
    orchestrator = Orchestrator(settings)
    task = tasks.claim_next(db, "developer", settings)
    db.commit()
    result = orchestrator.run_task(db, task)
    assert result["ok"], result
    assert task.status == "done"
    assert db.query(SelfDevelopmentRun).filter_by(agent_slug="developer").count() == 1


def test_browser_profiles_are_private_and_block_private_addresses(db, settings, monkeypatch):
    _allow_public(monkeypatch)
    engine = FakeBrowserEngine()
    research_browser = browser.AgentBrowser("research", settings, engine=engine)
    developer_browser = browser.AgentBrowser("developer", settings, engine=engine)
    assert research_browser.profile_dir != developer_browser.profile_dir

    first = research_browser.visit(db, "https://example.com/page", screenshot=True)
    assert first["ok"] and first["screenshot"], first
    assert developer_browser.visit(db, "https://example.com/other")["ok"]
    db.commit()
    assert db.query(BrowserProfile).count() == 2

    blocked = developer_browser.visit(db, "https://127.0.0.1/secret")
    assert blocked["blocked"] is True
    db.commit()
    assert db.query(BrowserActivity).filter_by(agent_slug="developer", status="blocked").count() == 1


def test_browse_site_task_uses_agent_browser(db, settings, monkeypatch):
    _allow_public(monkeypatch)
    register_all(db, settings)
    fake = FakeBrowserEngine()
    monkeypatch.setattr(browser, "get_engine", lambda slug, settings=None: fake)
    tasks.enqueue(
        db,
        title="Read pricing",
        assigned_to="research",
        kind="browse_site",
        payload={"url": "https://example.com/pricing"},
    )
    db.commit()
    orchestrator = Orchestrator(settings)
    task = tasks.claim_next(db, "research", settings)
    db.commit()
    result = orchestrator.run_task(db, task)
    assert result["ok"], result
    assert result["result"]["engine"] == "fake"
    assert db.query(BrowserActivity).filter_by(action="read", status="ok").count() == 1


def test_signup_waits_for_owner_then_creates_encrypted_account(db, settings, monkeypatch):
    _allow_public(monkeypatch)
    register_all(db, settings)
    fake = FakeBrowserEngine()
    monkeypatch.setattr(browser, "get_engine", lambda slug, settings=None: fake)
    tasks.enqueue(
        db,
        title="Register on tools site",
        assigned_to="research",
        kind="register_account",
        payload={"url": "https://tools.example.net/signup", "purpose": "keyword research"},
    )
    db.commit()
    orchestrator = Orchestrator(settings)
    task = tasks.claim_next(db, "research", settings)
    db.commit()

    first = orchestrator.run_task(db, task)
    assert first["blocked"] is True
    db.refresh(task)
    assert task.status == "blocked"
    account = db.query(WebAccount).one()
    assert account.status == "awaiting_owner"
    assert account.password_secret == ""
    request = db.query(OwnerRequest).filter_by(status="pending").one()
    assert "Website signup" in request.service

    owner_requests.resolve(db, request.reference, approve=True)
    db.commit()
    second = orchestrator.run_task(db, task)
    assert second["ok"], second
    db.refresh(account)
    assert account.status == "active"
    assert account.username and account.email.endswith("@" + settings.company_domain)
    assert fake.fields["password"]
    assert fake.fields["password"] not in account.password_secret
    assert secrets_vault.decrypt(account.password_secret) == fake.fields["password"]
    view = browser.account_view(account)
    assert "password_secret" not in view and view["has_credentials"] is True


def test_allowed_domain_signup_runs_without_owner_request(db, settings, monkeypatch):
    _allow_public(monkeypatch)
    allowed = settings.model_copy(update={"browser_allowed_domains": "example.net"})
    fake = FakeBrowserEngine()
    result = browser.AgentBrowser("marketing", allowed, engine=fake).register(
        db, url="https://tools.example.net/signup", purpose="campaign tracking"
    )
    assert result["ok"] and result["status"] == "active"
    assert db.query(OwnerRequest).count() == 0
    account = db.query(WebAccount).one()
    assert secrets_vault.decrypt(account.password_secret) == fake.fields["password"]

    again = browser.AgentBrowser("marketing", allowed, engine=fake).register(
        db, url="https://tools.example.net/signup", purpose="campaign tracking"
    )
    assert again["ok"] and again.get("existing") is True
    assert db.query(WebAccount).count() == 1


def test_signup_blocks_cleanly_when_no_form_engine_is_available(db, settings, monkeypatch):
    _allow_public(monkeypatch)
    allowed = settings.model_copy(update={"browser_allowed_domains": "example.net"})
    engine = browser.HttpEngine(allowed)
    result = browser.AgentBrowser("marketing", allowed, engine=engine).register(
        db, url="https://tools.example.net/signup"
    )
    assert result["blocked"] is True
    assert "Chromium" in result["reason"]


def test_secrets_vault_roundtrip_and_wrong_key():
    token = secrets_vault.encrypt("s3cret-pass", secret="key-a")
    assert token != "s3cret-pass"
    assert secrets_vault.decrypt(token, secret="key-a") == "s3cret-pass"
    assert secrets_vault.decrypt(token, secret="key-b") == ""


def test_new_owner_commands(db, settings):
    register_all(db, settings)

    queued = commands.handle(db, "/selfdev finance", settings=settings)
    assert "finance" in queued
    assert db.query(TaskRecord).filter_by(kind="self_develop", assigned_to="finance").count() == 1
    assert "Unknown agent" in commands.handle(db, "/selfdev nobody", settings=settings)

    queued = commands.handle(db, "/browse https://example.com", settings=settings)
    assert "example.com" in queued
    assert db.query(TaskRecord).filter_by(kind="browse_site").count() == 1
    assert "Use: /browse" in commands.handle(db, "/browse", settings=settings)

    queued = commands.handle(db, "/register https://tools.example.net research", settings=settings)
    assert "research" in queued and "tools.example.net" in queued
    assert db.query(TaskRecord).filter_by(kind="register_account").count() == 1
    assert "cannot register accounts" in commands.handle(
        db, "/register https://tools.example.net finance", settings=settings
    )

    assert commands.handle(db, "/accounts", settings=settings) == "No website accounts yet."
    assert "PRIVATE BROWSER" in commands.handle(db, "/browser", settings=settings)


def test_capabilities_api_is_owner_only_and_answers_questions(db):
    with TestClient(app) as client:
        login = client.post("/api/auth/owner/login", json={"password": "test-owner-password"})
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        assert client.get("/api/capabilities").status_code == 401
        capabilities = client.get("/api/capabilities", headers=headers)
        assert capabilities.status_code == 200
        body = capabilities.json()
        assert body["owner_qa"]["available"] is True
        assert "browser" in body and "allowed_domains" in body["browser"]
        assert client.get("/api/accounts", headers=headers).json() == []

        qa = client.post("/api/qa", json={"question": "how much cash do we have?"}, headers=headers)
        assert qa.status_code == 200
        assert "MONEY" in qa.json()["reply"]
        assert client.post("/api/qa", json={"question": ""}, headers=headers).status_code == 400

        queued = client.post("/api/agents/research/self-develop", headers=headers)
        assert queued.status_code == 201
        assert queued.json()["agent"] == "research"
        assert client.post("/api/agents/unknown/self-develop", headers=headers).status_code == 404
