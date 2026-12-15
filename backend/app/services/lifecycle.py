"""Autonomous lifecycle manager.

startup() runs once after deployment. The daily/weekly/monthly loops are
idempotent per period: a Setting key records the last run.

RESEARCH -> ANALYZE -> SELECT -> BUILD -> TEST -> MARKET -> SELL -> MEASURE -> IMPROVE
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..agents.registry import register_all
from ..config import Settings, get_settings
from ..models import AgentRecord, KnowledgeItem, LifecycleRun, Opportunity, Project, TaskRecord
from . import acquisition, audit, finance, memory, notifications, owner_requests, portfolio, tasks
from .notifications import Sender
from .orchestrator import Orchestrator, get_orchestrator


def _period_key(name: str, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    if name == "daily":
        return f"lifecycle:daily:{now:%Y-%m-%d}"
    if name == "weekly":
        return f"lifecycle:weekly:{now:%G-W%V}"
    if name == "monthly":
        return f"lifecycle:monthly:{now:%Y-%m}"
    return f"lifecycle:{name}:{now:%Y-%m-%d}"


def _claim_period(db: Session, name: str) -> bool:
    key = _period_key(name)
    if finance.get_setting(db, key):
        return False
    finance.set_setting(db, key, datetime.now(timezone.utc).isoformat())
    db.commit()
    return True


# --------------------------------------------------------------------------- #
# Startup
# --------------------------------------------------------------------------- #
def startup(db: Session, settings: Settings | None = None, sender: Sender | None = None) -> dict:
    settings = settings or get_settings()
    checks: dict[str, object] = {}

    # 1. Agents and identities.
    agents = register_all(db, settings)
    checks["agents_registered"] = len(agents)

    # 2. Infrastructure / configuration checks.
    coverage = acquisition.coverage(db, settings)
    checks["services"] = coverage
    checks["ai_enabled"] = settings.ai_enabled
    from . import browser as browser_service

    checks["browser"] = browser_service.engine_status(settings)["engine"]
    checks["database_url_kind"] = settings.database_url.split(":")[0]
    checks["owner_telegram_configured"] = bool(settings.owner_telegram_id and settings.telegram_bot_token)

    # 3. Agent email identities (planned until a provider is authorized).
    from ..models import EmailAccount

    for agent in agents:
        address = f"{agent.slug}@{settings.company_domain}"
        if db.execute(select(EmailAccount).where(EmailAccount.address == address)).scalar_one_or_none() is None:
            db.add(EmailAccount(address=address, agent_slug=agent.slug, provider="not_configured", status="planned"))

    # 4. Organizational budget.
    state = finance.money_state(db, settings)
    checks["available_cash_cents"] = state.available_cash_cents
    checks["net_profit_cents"] = state.net_profit_cents

    # 5. Shared knowledge base seed (facts only, no invented market data).
    if db.execute(select(func.count(KnowledgeItem.id))).scalar_one() == 0:
        memory.add_knowledge(
            db,
            title="Operating principles",
            content=(
                "Only owner-approved facts are treated as revenue. Unconfirmed payments are never revenue. "
                "Agents never invent market data; every opportunity keeps its source URLs. "
                "Security, finance and owner-privilege settings can only change with owner approval."
            ),
            tags="policy,governance",
            author="system",
        )

    # 6. First operating tasks.
    tasks.enqueue(
        db,
        title="Start the first business discovery cycle",
        assigned_to="research",
        kind="discover_opportunities",
        created_by="ceo",
        priority=2,
        dedupe_key="discovery:initial",
    )
    tasks.enqueue(
        db,
        title="Review budget and profit allocation",
        assigned_to="finance",
        kind="budget_review",
        created_by="ceo",
        priority=3,
        dedupe_key=f"finance:budget:{datetime.now(timezone.utc):%Y-%m-%d}",
    )
    tasks.enqueue(
        db,
        title="Review access and financial controls",
        assigned_to="risk",
        kind="audit_review",
        created_by="ceo",
        priority=3,
        dedupe_key=f"risk:audit:{datetime.now(timezone.utc):%Y-%m-%d}",
    )

    audit.record(db, actor="system", action="system.startup", entity="company", data={"checks": checks})
    db.commit()

    summary = (
        "SYSTEM STARTED\n\n"
        f"Agents: {len(agents)}\n"
        f"AI providers: {'configured' if settings.ai_enabled else 'missing keys'}\n"
        f"Search API: {'configured' if coverage['search_api'] else 'missing, owner request will be created'}\n"
        f"Payments: {'configured' if coverage['payment'] else 'missing, owner request will be created'}\n"
        f"Available cash: {state.available_cash_cents / 100:.2f} {settings.payment_currency}\n"
        f"Reserve floor: {settings.min_reserve_cents / 100:.2f} {settings.payment_currency}\n"
        "The first discovery, budget and risk tasks are queued."
    )
    notifications.notify(db, summary, sender)
    db.commit()
    return {"checks": checks, "summary": summary, "agents": [a.slug for a in agents]}


def ensure_started(db: Session, settings: Settings | None = None, sender: Sender | None = None) -> dict | None:
    settings = settings or get_settings()
    if not settings.autonomous_enabled:
        return None
    if finance.get_setting(db, "startup_completed"):
        return None
    result = startup(db, settings, sender)
    finance.set_setting(db, "startup_completed", datetime.now(timezone.utc).isoformat())
    db.commit()
    return result


# --------------------------------------------------------------------------- #
# Loops
# --------------------------------------------------------------------------- #
def run_daily(db: Session, settings: Settings | None = None, sender: Sender | None = None, orchestrator: Orchestrator | None = None) -> dict:
    settings = settings or get_settings()
    run = LifecycleRun(loop="daily", status="running")
    db.add(run)
    db.flush()
    if not _claim_period(db, "daily"):
        run.status = "skipped"
        run.summary = json.dumps({"reason": "already ran today"})
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        return {"status": "skipped"}

    portfolio.sync_revenue(db)
    tasks.enqueue(db, title="Daily operating review", assigned_to="ceo", kind="daily_review", created_by="scheduler", priority=2, dedupe_key=f"ceo:daily:{datetime.now(timezone.utc):%Y-%m-%d}")
    tasks.enqueue(db, title="Review portfolio performance", assigned_to="strategy", kind="review_portfolio", created_by="scheduler", priority=5, dedupe_key=f"strategy:portfolio:{datetime.now(timezone.utc):%Y-%m-%d}")
    db.commit()

    orch = orchestrator or get_orchestrator(settings)
    results = orch.process_queue(db, limit=settings.max_tasks_per_cycle)
    run.status = "done"
    run.summary = json.dumps({"tasks": len(results), "ok": sum(1 for r in results if r.get("ok"))})
    run.finished_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "done", "tasks": len(results)}


def run_weekly(db: Session, settings: Settings | None = None, sender: Sender | None = None, orchestrator: Orchestrator | None = None) -> dict:
    settings = settings or get_settings()
    run = LifecycleRun(loop="weekly", status="running")
    db.add(run)
    db.flush()
    if not _claim_period(db, "weekly"):
        run.status = "skipped"
        run.finished_at = datetime.now(timezone.utc)
        run.summary = json.dumps({"reason": "already ran this week"})
        db.commit()
        return {"status": "skipped"}

    tasks.enqueue(db, title="Weekly business review", assigned_to="ceo", kind="weekly_review", created_by="scheduler", priority=2, dedupe_key=_period_key("weekly"))
    tasks.enqueue(db, title="Weekly improvement cycle", assigned_to="ceo", kind="improvement_cycle", created_by="scheduler", priority=4, dedupe_key="ceo:improvements")
    tasks.enqueue(db, title="Weekly opportunity discovery", assigned_to="research", kind="discover_opportunities", created_by="scheduler", priority=4, dedupe_key=f"discovery:{_period_key('weekly')}")
    from ..agents.registry import AGENTS_BY_SLUG

    for slug in sorted(AGENTS_BY_SLUG):
        tasks.enqueue(
            db,
            title=f"Weekly self-development for {slug}",
            assigned_to=slug,
            kind="self_develop",
            created_by="scheduler",
            priority=6,
            dedupe_key=f"selfdev:{slug}:{_period_key('weekly')}",
        )
    db.commit()
    orch = orchestrator or get_orchestrator(settings)
    results = orch.process_queue(db, limit=settings.max_tasks_per_cycle)
    run.status = "done"
    run.summary = json.dumps({"tasks": len(results)})
    run.finished_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "done", "tasks": len(results)}


def run_monthly(db: Session, settings: Settings | None = None, sender: Sender | None = None, orchestrator: Orchestrator | None = None) -> dict:
    settings = settings or get_settings()
    run = LifecycleRun(loop="monthly", status="running")
    db.add(run)
    db.flush()
    if not _claim_period(db, "monthly"):
        run.status = "skipped"
        run.finished_at = datetime.now(timezone.utc)
        run.summary = json.dumps({"reason": "already ran this month"})
        db.commit()
        return {"status": "skipped"}

    tasks.enqueue(db, title="Monthly financial close", assigned_to="finance", kind="monthly_close", created_by="scheduler", priority=1, dedupe_key=f"finance:close:{datetime.now(timezone.utc):%Y-%m}")
    tasks.enqueue(db, title="Monthly strategy review", assigned_to="ceo", kind="monthly_review", created_by="scheduler", priority=2, dedupe_key=_period_key("monthly"))
    db.commit()
    orch = orchestrator or get_orchestrator(settings)
    results = orch.process_queue(db, limit=settings.max_tasks_per_cycle)
    run.status = "done"
    run.summary = json.dumps({"tasks": len(results)})
    run.finished_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "done", "tasks": len(results)}


def run_recovery(db: Session, settings: Settings | None = None, orchestrator: Orchestrator | None = None) -> dict:
    settings = settings or get_settings()
    orch = orchestrator or get_orchestrator(settings)
    stale = orch.recover_stale(db)
    closed = orch.close_circuits(db)
    if finance.flag_low_liquidity(db, settings):
        notifications.notify(db, "LOW LIQUIDITY: available cash is under the reserve floor.")
        db.commit()
    return {"stale_tasks_requeued": stale, "circuits_closed": closed}


# --------------------------------------------------------------------------- #
# Status snapshots
# --------------------------------------------------------------------------- #
def company_status(db: Session, settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    state = finance.money_state(db, settings)
    agents = db.execute(select(AgentRecord)).scalars().all()
    projects = db.execute(select(Project)).scalars().all()
    opportunities = db.execute(select(Opportunity)).scalars().all()
    return {
        "company": settings.company_name,
        "environment": settings.environment,
        "paused": not settings.autonomous_enabled,
        "agents_total": len(agents),
        "agents_active": sum(1 for a in agents if a.status == "active"),
        "projects": {
            "total": len(projects),
            "live": sum(1 for p in projects if p.status == "live"),
            "proposed": sum(1 for p in projects if p.status == "proposed"),
            "stopped": sum(1 for p in projects if p.status == "stopped"),
        },
        "opportunities": {
            "total": len(opportunities),
            "discovered": sum(1 for o in opportunities if o.status == "discovered"),
            "selected": sum(1 for o in opportunities if o.status == "selected"),
            "rejected": sum(1 for o in opportunities if o.status == "rejected"),
        },
        "open_tasks": len(tasks.open_tasks(db)),
        "owner_requests_pending": len(owner_requests.pending(db)),
        "finance": {
            "gross_revenue_cents": state.gross_revenue_cents,
            "expenses_cents": state.operating_expenses_cents + state.ai_costs_cents + state.infrastructure_cents,
            "net_profit_cents": state.net_profit_cents,
            "available_cash_cents": state.available_cash_cents,
            "currency": state.currency,
        },
        "ai_cost_cents_total": state.ai_costs_cents,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
