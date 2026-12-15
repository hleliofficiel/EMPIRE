"""Owner command layer shared by Telegram and the HTTP API.

Every command is owner-only except natural conversation, which is also
owner-only. Secrets are never included in replies. Replies follow the owner's
chosen language (English by default, set with /language <code>).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import (
    AgentRecord,
    AuditLog,
    Customer,
    Expense,
    LifecycleRun,
    Opportunity,
    Order,
    Payment,
    ServiceRequirement,
    TaskRecord,
    WebAccount,
    Withdrawal,
)
from . import acquisition, audit, finance, i18n, notifications, owner_qa, owner_requests, portfolio, tasks
from .ai_providers import ProviderManager, get_manager
from .lifecycle import company_status
from .notifications import Sender


def _help(lang: str) -> str:
    return (
        i18n.tr(lang, "help.title")
        + "\n"
        "/start /help /status /agents /projects /opportunities /research <query>\n"
        "/revenue /expenses /profit /budget /customers /sales /tasks /logs /report\n"
        "/pause /resume /shutdown /withdrawals\n"
        "/services /owner_requests /owner_approve REF /owner_reject REF\n"
        "/policy_approve ID /project_approve ID /project_stop ID\n"
        "/withdraw AMOUNT /confirm_withdrawal ID\n"
        "/language CODE /languages\n"
        "/ask QUESTION /selfdev [AGENT] /browser [AGENT] /browse URL\n"
        "/accounts /register URL [AGENT]\n"
        "/tools /discoveries /capabilities /perf /sandbox /skills\n"
        + i18n.tr(lang, "help.chat")
    )


HELP = _help(i18n.DEFAULT_LANGUAGE)


def _money(cents: int, currency: str = "USD") -> str:
    return f"{cents / 100:,.2f} {currency}"


def _paused(db: Session) -> bool:
    return finance.get_setting(db, "autonomous_paused") == "1"


def handle(
    db: Session,
    text: str,
    *,
    actor: str = "owner",
    settings: Settings | None = None,
    sender: Sender | None = None,
    ai: ProviderManager | None = None,
) -> str:
    settings = settings or get_settings()
    text = (text or "").strip()
    lang = i18n.get_language(db)

    def tr(key: str, **kwargs) -> str:
        return i18n.tr(lang, key, **kwargs)

    if not text:
        return _help(lang)
    if text.startswith("/"):
        command, _, argument = text.partition(" ")
        argument = argument.strip()
    else:
        command, argument = "chat", text

    command = command.split("@")[0].lower()

    if command in ("/start", "/help"):
        return _help(lang)
    if command == "/language":
        if not argument or not i18n.is_supported(argument):
            return tr("lang.usage", codes=i18n.language_names())
        code = i18n.set_language(db, argument)
        audit.record(db, actor=actor, action="owner.language", entity="company", data={"language": code})
        db.commit()
        return i18n.tr(code, "lang.set", name=i18n.language_name(code))
    if command == "/languages":
        return tr("lang.list", codes=i18n.language_names())
    if command == "/status":
        s = company_status(db, settings)
        return tr(
            "status.body",
            company=s["company"],
            mode=tr("status.paused") if _paused(db) or s["paused"] else tr("status.running"),
            agents_active=s["agents_active"],
            agents_total=s["agents_total"],
            live=s["projects"]["live"],
            proposed=s["projects"]["proposed"],
            opportunities=s["opportunities"]["total"],
            open_tasks=s["open_tasks"],
            owner_requests=s["owner_requests_pending"],
            revenue=_money(s["finance"]["gross_revenue_cents"], s["finance"]["currency"]),
            net_profit=_money(s["finance"]["net_profit_cents"], s["finance"]["currency"]),
            available_cash=_money(s["finance"]["available_cash_cents"], s["finance"]["currency"]),
            ai_cost=_money(s["ai_cost_cents_total"], s["finance"]["currency"]),
        )
    if command == "/agents":
        agents = db.execute(select(AgentRecord).order_by(AgentRecord.id)).scalars().all()
        lines = [tr("agents.header")]
        for a in agents:
            lines.append(
                tr(
                    "agents.line",
                    name=a.name,
                    slug=a.slug,
                    status=a.status,
                    done=a.tasks_completed,
                    failed=a.tasks_failed,
                    score=a.performance_score,
                )
            )
        return "\n".join(lines)
    if command == "/projects":
        projects = db.execute(select(Project).order_by(Project.id.desc())).scalars().all()
        if not projects:
            return tr("noProjects")
        lines = [tr("projects.header")]
        for p in projects:
            lines.append(
                tr(
                    "projects.line",
                    id=p.id,
                    name=p.name,
                    status=p.status,
                    budget=_money(p.budget_cents),
                    spent=_money(p.spent_cents),
                    revenue=_money(p.revenue_cents),
                )
            )
        return "\n".join(lines)
    if command == "/opportunities":
        opps = db.execute(select(Opportunity).order_by(Opportunity.total_score.desc()).limit(15)).scalars().all()
        if not opps:
            return tr("noOpportunities")
        lines = [tr("opportunities.header")]
        for o in opps:
            lines.append(
                tr("opportunities.line", id=o.id, title=o.title[:70], score=o.total_score, status=o.status)
            )
        return "\n".join(lines)
    if command == "/research":
        if not argument:
            return tr("research.usage")
        task = tasks.enqueue(
            db,
            title=f"Research: {argument[:120]}",
            assigned_to="research",
            kind="research_topic",
            payload={"query": argument},
            created_by="owner",
            priority=1,
        )
        db.commit()
        return tr("research.queued", id=task.id, query=argument)
    if command == "/revenue":
        state = finance.money_state(db, settings)
        return (
            tr(
                "revenue.body",
                gross=_money(state.gross_revenue_cents, state.currency),
                refunds=_money(state.refunds_cents, state.currency),
                fees=_money(state.fees_cents, state.currency),
            )
            + "\n"
            + tr("revenue.pending")
        )
    if command == "/expenses":
        state = finance.money_state(db, settings)
        rows = db.execute(select(Expense).order_by(Expense.id.desc()).limit(10)).scalars().all()
        lines = [
            tr(
                "expenses.body",
                operating=_money(state.operating_expenses_cents, state.currency),
                ai=_money(state.ai_costs_cents, state.currency),
                infrastructure=_money(state.infrastructure_cents, state.currency),
            )
        ]
        for e in rows:
            lines.append(f"#{e.id} {e.category} {_money(e.amount_cents)} {e.description[:40]}")
        return "\n".join(lines)
    if command == "/profit":
        state = finance.money_state(db, settings)
        return tr(
            "profit.body",
            net=_money(state.net_profit_cents, state.currency),
            taxes=_money(state.taxes_cents, state.currency),
            cash=_money(state.available_cash_cents, state.currency),
            distributable=_money(state.distributable_to_owner_cents, state.currency),
        )
    if command == "/budget":
        b = finance.budget_snapshot(db, settings)
        policy = b["policy"]
        policy_text = (
            tr(
                "budget.policy",
                owner=policy["owner_pct"],
                reserve=policy["reserve_pct"],
                reinvest=policy["reinvest_pct"],
                innovation=policy["innovation_pct"],
            )
            if policy
            else tr("budget.noPolicy")
        )
        return tr(
            "budget.body",
            cash=_money(b["available_cash_cents"]),
            reserve=_money(b["reserved_cents"]),
            spendable=_money(b["spendable_above_reserve_cents"]),
            limit=_money(b["auto_spend_limit_cents"]),
            limit_state=tr("budget.enabled") if b["auto_spend_enabled"] else tr("budget.disabled"),
            ai_left=_money(b["ai_budget_remaining_cents"]),
            policy=policy_text,
        )
    if command == "/customers":
        customers = db.execute(select(Customer).order_by(Customer.id.desc()).limit(20)).scalars().all()
        if not customers:
            return tr("noCustomers")
        return tr("customers.header") + "\n" + "\n".join(f"#{c.id} {c.name} <{c.email}>" for c in customers)
    if command == "/sales":
        orders = db.execute(select(Order).order_by(Order.id.desc()).limit(15)).scalars().all()
        payments = db.execute(select(Payment).order_by(Payment.id.desc()).limit(10)).scalars().all()
        lines = [tr("sales.header")]
        for o in orders:
            lines.append(f"#{o.id} {o.reference} {o.status} {_money(o.amount_cents, o.currency)}")
        lines.append(tr("sales.payments"))
        for p in payments:
            lines.append(
                f"#{p.id} {p.provider} {p.status} {_money(p.amount_cents, p.currency)} fee {_money(p.fee_cents)}"
            )
        return "\n".join(lines)
    if command == "/tasks":
        rows = db.execute(
            select(TaskRecord)
            .where(TaskRecord.status.in_(("queued", "running", "blocked")))
            .order_by(TaskRecord.priority)
            .limit(20)
        ).scalars().all()
        if not rows:
            return tr("noTasks")
        return tr("tasks.header") + "\n" + "\n".join(
            f"#{t.id} [{t.status}] {t.assigned_to}: {t.title[:70]}" for t in rows
        )
    if command == "/logs":
        entries = audit.verify_chain(db)
        rows = db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(12)).scalars().all()
        lines = [
            tr(
                "logs.header",
                state=tr("logs.ok") if entries[0] else tr("logs.broken"),
                count=entries[1],
            )
        ]
        for r in rows:
            lines.append(f"#{r.id} {r.actor} {r.action} {r.entity}:{r.entity_id}")
        return "\n".join(lines)
    if command == "/report":
        return _report(db, settings, lang)
    if command == "/pause":
        finance.set_setting(db, "autonomous_paused", "1")
        audit.record(db, actor=actor, action="system.paused", entity="company", data={})
        db.commit()
        notifications.notify(db, tr("pause.notify"), sender)
        return tr("pause.reply")
    if command == "/resume":
        finance.set_setting(db, "autonomous_paused", "0")
        audit.record(db, actor=actor, action="system.resumed", entity="company", data={})
        db.commit()
        notifications.notify(db, tr("resume.notify"), sender)
        return tr("resume.reply")
    if command == "/shutdown":
        finance.set_setting(db, "autonomous_paused", "1")
        audit.record(db, actor=actor, action="system.shutdown", entity="company", data={})
        db.commit()
        notifications.notify(db, tr("shutdown.notify"), sender)
        return tr("shutdown.reply")
    if command == "/services":
        rows = db.execute(select(ServiceRequirement).order_by(ServiceRequirement.id.desc()).limit(20)).scalars().all()
        cov = acquisition.coverage(db, settings)
        coverage = ", ".join(f"{k}={'yes' if v else 'no'}" for k, v in cov.items())
        lines = [tr("services.header"), tr("services.coverage", coverage=coverage)]
        for r in rows:
            lines.append(f"#{r.id} {r.name} [{r.status}] cost {_money(r.estimated_cost_cents)}")
        return "\n".join(lines)
    if command == "/owner_requests":
        rows = owner_requests.pending(db)
        if not rows:
            return tr("noOwnerRequests")
        return tr("ownerRequests.header") + "\n" + "\n".join(
            tr("ownerRequests.line", reference=r.reference, service=r.service, by=r.requested_by) for r in rows
        )
    if command == "/owner_approve":
        if not argument:
            return tr("ownerApprove.usage")
        try:
            request = owner_requests.resolve(db, argument, approve=True, sender=sender)
            db.commit()
            return tr("ownerApprove.ok", reference=request.reference)
        except ValueError as exc:
            return tr("ownerApprove.fail", error=exc)
    if command == "/owner_reject":
        if not argument:
            return tr("ownerReject.usage")
        try:
            request = owner_requests.resolve(db, argument, approve=False, sender=sender)
            db.commit()
            return tr("ownerReject.ok", reference=request.reference)
        except ValueError as exc:
            return tr("ownerReject.fail", error=exc)
    if command == "/policy_approve":
        try:
            policy = finance.approve_policy(db, int(argument), approved_by=actor)
            db.commit()
        except (ValueError, TypeError) as exc:
            return tr("policyApprove.fail", error=exc)
        return tr(
            "policyApprove.ok",
            id=policy.id,
            owner=policy.owner_pct,
            reserve=policy.reserve_pct,
            reinvest=policy.reinvest_pct,
            innovation=policy.innovation_pct,
        )
    if command == "/project_approve":
        try:
            project = portfolio.approve_project(db, int(argument), settings=settings)
            db.commit()
        except (ValueError, TypeError, finance.SpendingError) as exc:
            return tr("projectApprove.fail", error=exc)
        return tr("projectApprove.ok", id=project.id, budget=_money(project.budget_cents))
    if command == "/project_stop":
        try:
            project = portfolio.stop(db, int(argument), "Stopped by the owner", actor=actor)
            db.commit()
        except (ValueError, TypeError) as exc:
            return tr("projectStop.fail", error=exc)
        return tr("projectStop.ok", id=project.id)
    if command == "/withdraw":
        try:
            amount = int(round(float(argument.replace(",", "")) * 100))
            withdrawal = finance.request_withdrawal(db, amount)
            db.commit()
        except (ValueError, TypeError) as exc:
            return tr("withdraw.fail", error=exc)
        return tr("withdraw.ok", id=withdrawal.id, amount=_money(amount))
    if command == "/withdrawals":
        state = finance.money_state(db, settings)
        rows = db.execute(select(Withdrawal).order_by(Withdrawal.id.desc()).limit(10)).scalars().all()
        lines = [
            tr(
                "withdrawals.body",
                distributable=_money(state.distributable_to_owner_cents, state.currency),
                paid=_money(state.owner_distributions_paid_cents, state.currency),
            )
        ]
        for w in rows:
            lines.append(tr("withdrawals.line", id=w.id, status=w.status, amount=_money(w.amount_cents)))
        return "\n".join(lines)
    if command == "/confirm_withdrawal":
        try:
            withdrawal = finance.confirm_withdrawal(db, int(argument))
            db.commit()
        except (ValueError, TypeError) as exc:
            return tr("confirmWithdrawal.fail", error=exc)
        return tr("confirmWithdrawal.ok", id=withdrawal.id)
    if command == "/improvements":
        from ..models import Improvement

        rows = db.execute(select(Improvement).order_by(Improvement.id.desc()).limit(10)).scalars().all()
        if not rows:
            return tr("noImprovements")
        return tr("improvements.header") + "\n" + "\n".join(
            f"#{i.id} [{i.status}] {i.title[:80]}" for i in rows
        )
    if command == "/ask":
        if not argument:
            return tr("ask.usage")
        return owner_qa.answer(db, argument, settings=settings, ai=ai, lang=lang, actor=actor, sender=sender)
    if command == "/selfdev":
        from ..agents.registry import AGENTS_BY_SLUG

        slugs = [argument] if argument else sorted(AGENTS_BY_SLUG)
        if any(slug not in AGENTS_BY_SLUG for slug in slugs):
            return tr("selfdev.unknown", slug=argument)
        for slug in slugs:
            tasks.enqueue(
                db,
                title=f"Self-development review for {slug}",
                assigned_to=slug,
                kind="self_develop",
                created_by=actor,
                priority=4,
                dedupe_key=f"selfdev:{slug}:manual",
            )
        db.commit()
        return tr("selfdev.queued", count=len(slugs), agents=", ".join(slugs))
    if command == "/browser":
        from ..services import browser as browser_service

        status = browser_service.engine_status(settings)
        engine_text = tr("browser.playwright") if status["can_register"] else tr("browser.httpOnly")
        domains = ", ".join(browser_service.allowed_domains(settings)) or tr("qa.none")
        lines = [tr("browser.header", engine=engine_text, domains=domains)]
        summary = browser_service.profile_summary(db, argument or None)
        if not summary:
            lines.append(tr("browser.none"))
        for item in summary:
            state = tr("browser.ready") if item["status"] == "ready" else item["status"]
            lines.append(
                tr(
                    "browser.line",
                    slug=item["agent"],
                    status=state,
                    last=item["last_action"] or tr("browser.lastNone"),
                )
            )
        return "\n".join(lines)
    if command == "/browse":
        if not argument:
            return tr("browse.usage")
        task = tasks.enqueue(
            db,
            title=f"Browse: {argument[:120]}",
            assigned_to="research",
            kind="browse_site",
            payload={"url": argument},
            created_by=actor,
            priority=1,
        )
        db.commit()
        return tr("browse.queued", id=task.id, url=argument)
    if command == "/accounts":
        rows = db.execute(select(WebAccount).order_by(WebAccount.id.desc()).limit(20)).scalars().all()
        if not rows:
            return tr("noAccounts")
        return tr("accounts.header") + "\n" + "\n".join(
            tr(
                "accounts.line",
                id=a.id,
                agent=a.agent_slug,
                site=a.site,
                status=a.status,
                username=a.username or "-",
            )
            for a in rows
        )
    if command == "/register":
        if not argument:
            return tr("register.usage")
        parts = argument.split()
        url = parts[0]
        agent = parts[1] if len(parts) > 1 else "research"
        from ..agents.registry import AGENTS_BY_SLUG

        allowed = sorted(slug for slug, cls in AGENTS_BY_SLUG.items() if "register_account" in cls.permissions)
        if agent not in allowed:
            return tr("register.allowed", agent=agent, agents=", ".join(allowed))
        if "://" not in url:
            url = "https://" + url
        task = tasks.enqueue(
            db,
            title=f"Register on {url[:100]}",
            assigned_to=agent,
            kind="register_account",
            payload={"url": url, "purpose": "owner requested signup"},
            created_by=actor,
            priority=1,
        )
        db.commit()
        return tr("register.queued", id=task.id, agent=agent, url=url)
    if command == "/tools":
        from ..services import tool_registry

        tool_registry.ensure_seeded(db, settings)
        rows = tool_registry.list_tools(db)
        if not rows:
            return tr("noTools")
        lines = [tr("tools.header")]
        for t in rows[:40]:
            lines.append(tr("tools.line", name=t.name, status="on" if t.enabled else "off"))
        return "\n".join(lines)
    if command == "/discoveries":
        from ..models import TechCandidate
        from ..services import opensource_discovery

        rows = db.execute(select(TechCandidate).order_by(TechCandidate.stars.desc()).limit(20)).scalars().all()
        if not rows:
            return tr("noDiscoveries")
        inv = opensource_discovery.inventory(db)
        lines = [tr("discoveries.header", total=inv["total"])]
        for c in rows:
            lines.append(tr("discoveries.line", name=c.name[:40], stars=c.stars, state=c.state))
        return "\n".join(lines)
    if command == "/capabilities":
        from ..services import tech_inventory

        rows = tech_inventory.list_capabilities(db)
        if not rows:
            return tr("noCapabilities")
        lines = [tr("capabilities.header")]
        for r in rows:
            lines.append(tr("capabilities.line", capability=r.capability, provider=r.provider, state=r.state))
        return "\n".join(lines)
    if command == "/perf":
        from ..services import observability

        sysm = observability.system_metrics(db, days=30)
        am = observability.agent_metrics(db, days=30)
        lines = [tr("perf.header")]
        lines.append(
            tr(
                "perf.system",
                tasks=sysm["tasks_total"],
                done=sysm["tasks_done"],
                failed=sysm["tasks_failed"],
                ai_cost=_money(sysm["ai_cost_cents"]),
                success=sysm["success_rate"],
            )
        )
        for a in am[:15]:
            lines.append(tr("perf.agent", slug=a["slug"], done=a["tasks_completed"], failed=a["tasks_failed"], score=a["performance_score"]))
        return "\n".join(lines)
    if command == "/sandbox":
        from ..services import sandbox_backend

        info = sandbox_backend.describe()
        return tr("sandbox.header", backend=info["backend"])
    if command == "/skills":
        from ..services import skills as skills_service

        skills_service.ensure_seeded(db)
        total = skills_service.count_skills(db)
        return tr("skills.header", count=total)
    return _chat(db, argument or text, settings, ai, lang, actor=actor, sender=sender)


def _report(db: Session, settings: Settings, lang: str = i18n.DEFAULT_LANGUAGE) -> str:
    state = finance.money_state(db, settings)
    projects = portfolio.summary(db)
    policy = finance.active_policy(db)
    last_runs = db.execute(select(LifecycleRun).order_by(LifecycleRun.id.desc()).limit(3)).scalars().all()
    return i18n.tr(
        lang,
        "report.body",
        gross=_money(state.gross_revenue_cents, state.currency),
        refunds=_money(state.refunds_cents),
        fees=_money(state.fees_cents),
        operating=_money(state.operating_expenses_cents),
        ai=_money(state.ai_costs_cents),
        infrastructure=_money(state.infrastructure_cents),
        taxes=_money(state.taxes_cents),
        net=_money(state.net_profit_cents),
        cash=_money(state.available_cash_cents),
        distributable=_money(state.distributable_to_owner_cents),
        projects_active=projects["active"],
        projects_total=projects["total"],
        policy=i18n.tr(lang, "report.policyApproved") if policy else i18n.tr(lang, "report.policyNotApproved"),
        loops=", ".join(sorted({r.loop for r in last_runs})) or i18n.tr(lang, "report.loopsNone"),
        generated=f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}",
    )


def _chat(
    db: Session,
    message: str,
    settings: Settings,
    ai: ProviderManager | None,
    lang: str = i18n.DEFAULT_LANGUAGE,
    *,
    actor: str = "owner",
    sender: Sender | None = None,
) -> str:
    return owner_qa.answer(db, message, settings=settings, ai=ai, lang=lang, actor=actor, sender=sender)
