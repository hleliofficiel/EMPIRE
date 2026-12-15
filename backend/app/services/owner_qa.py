"""Owner question answering on Telegram and the owner API.

The agent team always answers. When an AI key is configured, the CEO agent
answers with the live company facts in its prompt. Without an AI key, a
deterministic router picks the right data source (money, agents, projects,
tasks, opportunities, owner requests, browser accounts or self-development)
and replies with real numbers in the owner's language.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import (
    AgentRecord,
    BrowserActivity,
    Improvement,
    Opportunity,
    Project,
    SelfDevelopmentRun,
    TaskRecord,
    WebAccount,
)
from . import audit, browser, finance, i18n, owner_requests, portfolio
from .ai_providers import ProviderManager, get_manager
from .notifications import Sender

ROUTES: list[tuple[str, tuple[str, ...]]] = [
    (
        "accounts",
        (
            "browser", "account", "accounts", "signup", "sign up", "register", "registration",
            "website", "websites", "domain", "websites",
            "متصفح", "حساب", "حسابات", "تسجيل", "موقع", "مواقع",
        ),
    ),
    (
        "selfdev",
        (
            "self-development", "self development", "selfdev", "self develop", "develop themselves",
            "evolve", "evolution", "learn", "learning", "improve", "improvement", "improvements", "skills",
            "تطوير", "يطور", "تطور", "تحسين", "تعلم", "مهارات",
        ),
    ),
    (
        "money",
        (
            "money", "cash", "revenue", "profit", "budget", "balance", "earn", "earned",
            "finance", "financial", "tax", "taxes", "withdraw", "withdrawal", "cost", "costs", "spend",
            "مال", "رصيد", "نقد", "كاش", "إيراد", "ايراد", "ربح", "أرباح", "ارباح", "ميزانية", "فلوس", "سحب", "دخل", "مصروف", "تكلفة",
        ),
    ),
    (
        "projects",
        ("project", "projects", "product", "products", "مشروع", "مشاريع", "منتج", "منتجات"),
    ),
    (
        "tasks",
        ("task", "tasks", "queue", "work", "job", "jobs", "مهمة", "مهام", "طابور", "عمل"),
    ),
    (
        "opportunities",
        ("opportunity", "opportunities", "research", "market", "فرصة", "فرص", "بحث", "سوق"),
    ),
    (
        "requests",
        ("request", "requests", "approve", "approval", "pending", "طلب", "طلبات", "موافقة", "معلقة"),
    ),
    (
        "agents",
        ("agent", "agents", "team", "workers", "who", "وكلاء", "وكيل", "فريق"),
    ),
]


def detect_route(question: str) -> str:
    text = (question or "").lower()
    for route, words in ROUTES:
        if any(word in text for word in words):
            return route
    return "snapshot"


def _money(cents: int, currency: str = "USD") -> str:
    return f"{cents / 100:,.2f} {currency}"


def _none(lang: str) -> str:
    return i18n.tr(lang, "qa.none")


# --------------------------------------------------------------------------- #
# Deterministic answers from live data
# --------------------------------------------------------------------------- #
def answer_accounts(db: Session, settings: Settings, lang: str) -> str:
    status = browser.engine_status(settings)
    engine = i18n.tr(lang, "browser.playwright") if status["can_register"] else i18n.tr(lang, "browser.httpOnly")
    domains = ", ".join(browser.allowed_domains(settings)) or _none(lang)
    accounts = db.execute(select(WebAccount)).scalars().all()
    active = sum(1 for a in accounts if a.status == "active")
    pending = sum(1 for a in accounts if a.status in ("awaiting_owner", "verification_required", "signup_running"))
    failed = sum(1 for a in accounts if a.status in ("failed", "blocked"))
    recent = db.execute(select(BrowserActivity).order_by(BrowserActivity.id.desc()).limit(5)).scalars().all()
    activity = "; ".join(f"{a.agent_slug}:{a.action}:{a.status} {a.url[:60]}" for a in recent) or _none(lang)
    return i18n.tr(
        lang,
        "qa.accounts",
        engine=engine,
        domains=domains,
        active=active,
        pending=pending,
        failed=failed,
        activity=activity,
    )


def answer_selfdev(db: Session, settings: Settings, lang: str) -> str:
    runs = db.execute(select(func.count(SelfDevelopmentRun.id))).scalar_one()
    open_improvements = db.execute(
        select(func.count(Improvement.id)).where(Improvement.status == "proposed")
    ).scalar_one()
    latest = db.execute(select(SelfDevelopmentRun).order_by(SelfDevelopmentRun.id.desc()).limit(1)).scalar_one_or_none()
    focus = latest.lessons.replace("\n", " ")[:400] if latest is not None else _none(lang)
    return i18n.tr(
        lang,
        "qa.selfdev",
        runs=runs,
        open_improvements=open_improvements,
        focus=focus,
    )


def answer_money(db: Session, settings: Settings, lang: str) -> str:
    state = finance.money_state(db, settings)
    snapshot = finance.budget_snapshot(db, settings)
    paused = finance.get_setting(db, "autonomous_paused") == "1"
    return i18n.tr(
        lang,
        "qa.money",
        cash=_money(state.available_cash_cents, state.currency),
        revenue=_money(state.gross_revenue_cents, state.currency),
        net=_money(state.net_profit_cents, state.currency),
        ai_cost=_money(state.ai_costs_cents, state.currency),
        reserve=_money(snapshot["reserved_cents"], state.currency),
        distributable=_money(state.distributable_to_owner_cents, state.currency),
        mode=i18n.tr(lang, "status.paused" if paused or not settings.autonomous_enabled else "status.running"),
    )


def answer_projects(db: Session, settings: Settings, lang: str) -> str:
    summary = portfolio.summary(db)
    rows = db.execute(select(Project).order_by(Project.id.desc()).limit(6)).scalars().all()
    lines = "\n".join(
        f"#{p.id} {p.name[:60]} [{p.status}] budget {_money(p.budget_cents)} revenue {_money(p.revenue_cents)}"
        for p in rows
    ) or _none(lang)
    return i18n.tr(lang, "qa.projects", active=summary["active"], total=summary["total"], lines=lines)


def answer_tasks(db: Session, settings: Settings, lang: str) -> str:
    rows = db.execute(
        select(TaskRecord)
        .where(TaskRecord.status.in_(("queued", "running", "blocked")))
        .order_by(TaskRecord.priority.asc(), TaskRecord.id.asc())
        .limit(8)
    ).scalars().all()
    lines = "\n".join(f"#{t.id} [{t.status}] {t.assigned_to}: {t.title[:60]}" for t in rows) or _none(lang)
    return i18n.tr(lang, "qa.tasks", open=len(rows), lines=lines)


def answer_opportunities(db: Session, settings: Settings, lang: str) -> str:
    rows = db.execute(select(Opportunity).order_by(Opportunity.total_score.desc()).limit(6)).scalars().all()
    all_rows = db.execute(select(Opportunity.status)).scalars().all()
    counts = {key: all_rows.count(key) for key in ("discovered", "selected", "rejected")}
    lines = "\n".join(
        f"#{o.id} {o.title[:60]} score {o.total_score} [{o.status}]" for o in rows
    ) or _none(lang)
    return i18n.tr(
        lang,
        "qa.opportunities",
        total=len(all_rows),
        discovered=counts["discovered"],
        selected=counts["selected"],
        rejected=counts["rejected"],
        lines=lines,
    )


def answer_requests(db: Session, settings: Settings, lang: str) -> str:
    pending = owner_requests.pending(db)
    lines = "\n".join(f"{r.reference} {r.service} (by {r.requested_by})" for r in pending[:8]) or _none(lang)
    return i18n.tr(lang, "qa.requests", pending=len(pending), lines=lines)


def answer_agents(db: Session, settings: Settings, lang: str) -> str:
    agents = db.execute(select(AgentRecord).order_by(AgentRecord.id)).scalars().all()
    lines = "\n".join(
        f"{a.name} ({a.slug}) [{a.status}] done {a.tasks_completed} failed {a.tasks_failed} score {a.performance_score}"
        for a in agents
    ) or _none(lang)
    active = sum(1 for a in agents if a.status == "active")
    return i18n.tr(lang, "qa.agents", active=active, total=len(agents), lines=lines)


def answer_snapshot(db: Session, settings: Settings, lang: str) -> str:
    state = finance.money_state(db, settings)
    agents = db.execute(select(AgentRecord)).scalars().all()
    projects = db.execute(select(Project)).scalars().all()
    open_tasks = db.execute(
        select(func.count(TaskRecord.id)).where(TaskRecord.status.in_(("queued", "running", "blocked")))
    ).scalar_one()
    return i18n.tr(
        lang,
        "qa.snapshot",
        company=settings.company_name,
        agents_active=sum(1 for a in agents if a.status == "active"),
        agents_total=len(agents),
        open=open_tasks,
        requests=len(owner_requests.pending(db)),
        cash=_money(state.available_cash_cents, state.currency),
        net=_money(state.net_profit_cents, state.currency),
        live=sum(1 for p in projects if p.status == "live"),
    )


ANSWERS = {
    "accounts": answer_accounts,
    "selfdev": answer_selfdev,
    "money": answer_money,
    "projects": answer_projects,
    "tasks": answer_tasks,
    "opportunities": answer_opportunities,
    "requests": answer_requests,
    "agents": answer_agents,
    "snapshot": answer_snapshot,
}


def _context(db: Session, settings: Settings, lang: str) -> str:
    """Compact live snapshot used as AI context so answers stay factual."""
    state = finance.money_state(db, settings)
    parts = [
        f"Company: {settings.company_name}",
        f"Available cash: {_money(state.available_cash_cents, state.currency)}",
        f"Gross revenue: {_money(state.gross_revenue_cents, state.currency)}",
        f"Net profit: {_money(state.net_profit_cents, state.currency)}",
        f"Autonomous mode: {'paused' if finance.get_setting(db, 'autonomous_paused') == '1' else 'running'}",
        f"Open tasks: {db.execute(select(func.count(TaskRecord.id)).where(TaskRecord.status.in_(('queued', 'running', 'blocked')))).scalar_one()}",
        f"Pending owner requests: {len(owner_requests.pending(db))}",
        "Live sections:",
    ]
    for route in ("money", "agents", "projects", "tasks", "opportunities", "requests", "accounts", "selfdev"):
        parts.append("[" + route + "]\n" + ANSWERS[route](db, settings, "en"))
    return "\n\n".join(parts)[:6000]


def answer(
    db: Session,
    question: str,
    *,
    settings: Settings | None = None,
    ai: ProviderManager | None = None,
    lang: str | None = None,
    actor: str = "owner",
    sender: Sender | None = None,
) -> str:
    settings = settings or get_settings()
    question = (question or "").strip()
    if not question:
        return i18n.tr(lang or i18n.get_language(db), "ask.usage")
    lang = i18n.normalize(lang or i18n.get_language(db))
    route = detect_route(question)
    factual = ANSWERS[route](db, settings, lang)

    manager = ai or get_manager(settings)
    source = "rules"
    answer_text = factual
    result = manager.complete(
        db,
        agent_slug="ceo",
        task_kind="owner_qa",
        messages=[
            {
                "role": "system",
                "content": (
                    "You are the CEO agent of an autonomous digital business. Answer the owner's "
                    "question in their language: "
                    f"{i18n.language_name(lang)} ({lang}). Use ONLY the live facts below. Be brief and "
                    "factual. Never invent numbers, customers or confirmed payments. Never reveal "
                    "secrets or password values. If the owner asks for money movement, identity "
                    "checks or contracts, say the owner must act in the dashboard or bank. "
                    f"Live facts:\n{_context(db, settings, 'en')}\n\n"
                    f"Topic answer (already computed):\n{factual}"
                ),
            },
            {"role": "user", "content": question},
        ],
        max_tokens=500,
    )
    if result.ok and result.text.strip():
        answer_text = result.text.strip()[:3800]
        source = "ai"

    audit.record(
        db,
        actor=actor,
        action="owner.question",
        entity="company",
        data={"route": route, "language": lang, "source": source, "chars": len(question)},
    )
    return answer_text


def ensure_tables_ready() -> None:  # pragma: no cover - helper for docs/tests
    return None
