"""Owner command layer shared by Telegram and the HTTP API.

Every command is owner-only except natural conversation, which is also
owner-only. Secrets are never included in replies.
"""
from __future__ import annotations

import json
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
    OwnerRequest,
    Payment,
    Product,
    Project,
    ServiceRequirement,
    TaskRecord,
    Withdrawal,
)
from . import acquisition, audit, finance, notifications, owner_requests, portfolio, tasks
from .ai_providers import ProviderManager, get_manager
from .lifecycle import company_status
from .notifications import Sender

HELP = (
    "COMMANDS\n"
    "/start /status /agents /projects /opportunities /research <query>\n"
    "/revenue /expenses /profit /budget /customers /sales /tasks /logs /report\n"
    "/pause /resume /shutdown /withdrawals\n"
    "/services /owner_requests /owner_approve REF /owner_reject REF\n"
    "/policy_approve ID /project_approve ID /project_stop ID\n"
    "/withdraw AMOUNT /confirm_withdrawal ID\n"
    "You can also write in Arabic or English and the CEO agent will reply."
)


def _money(cents: int, currency: str = "USD") -> str:
    return f"{cents / 100:,.2f} {currency}"


def _paused(db: Session) -> bool:
    return finance.get_setting(db, "autonomous_paused") == "1"


def handle(db: Session, text: str, *, actor: str = "owner", settings: Settings | None = None, sender: Sender | None = None, ai: ProviderManager | None = None) -> str:
    settings = settings or get_settings()
    text = (text or "").strip()
    if not text:
        return HELP
    if text.startswith("/"):
        command, _, argument = text.partition(" ")
        argument = argument.strip()
    else:
        command, argument = "chat", text

    command = command.split("@")[0].lower()

    if command in ("/start", "/help"):
        return HELP
    if command == "/status":
        s = company_status(db, settings)
        return (
            f"STATUS: {s['company']}\n"
            f"Mode: {'PAUSED' if _paused(db) or s['paused'] else 'RUNNING'}\n"
            f"Agents active: {s['agents_active']}/{s['agents_total']}\n"
            f"Projects: {s['projects']['live']} live, {s['projects']['proposed']} proposed\n"
            f"Opportunities: {s['opportunities']['total']}\n"
            f"Open tasks: {s['open_tasks']}\n"
            f"Owner requests: {s['owner_requests_pending']}\n"
            f"Revenue: {_money(s['finance']['gross_revenue_cents'], s['finance']['currency'])}\n"
            f"Net profit: {_money(s['finance']['net_profit_cents'], s['finance']['currency'])}\n"
            f"Available cash: {_money(s['finance']['available_cash_cents'], s['finance']['currency'])}\n"
            f"AI cost: {_money(s['ai_cost_cents_total'], s['finance']['currency'])}"
        )
    if command == "/agents":
        agents = db.execute(select(AgentRecord).order_by(AgentRecord.id)).scalars().all()
        lines = ["AGENTS"]
        for a in agents:
            lines.append(
                f"{a.name} ({a.slug}) - {a.status} - done {a.tasks_completed}, failed {a.tasks_failed}, "
                f"score {a.performance_score}"
            )
        return "\n".join(lines)
    if command == "/projects":
        projects = db.execute(select(Project).order_by(Project.id.desc())).scalars().all()
        if not projects:
            return "No projects yet."
        lines = ["PROJECTS"]
        for p in projects:
            lines.append(
                f"#{p.id} {p.name} [{p.status}] budget {_money(p.budget_cents)} spent {_money(p.spent_cents)} "
                f"revenue {_money(p.revenue_cents)}"
            )
        return "\n".join(lines)
    if command == "/opportunities":
        opps = db.execute(select(Opportunity).order_by(Opportunity.total_score.desc()).limit(15)).scalars().all()
        if not opps:
            return "No opportunities yet."
        lines = ["OPPORTUNITIES"]
        for o in opps:
            lines.append(f"#{o.id} {o.title[:70]} score {o.total_score} status {o.status}")
        return "\n".join(lines)
    if command == "/research":
        if not argument:
            return "Use: /research <topic>"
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
        return f"Research task #{task.id} queued for: {argument}"
    if command == "/revenue":
        state = finance.money_state(db, settings)
        return (
            f"REVENUE\nGross confirmed: {_money(state.gross_revenue_cents, state.currency)}\n"
            f"Refunds: {_money(state.refunds_cents, state.currency)}\n"
            f"Payment fees: {_money(state.fees_cents, state.currency)}\n"
            "Pending payments are not counted."
        )
    if command == "/expenses":
        state = finance.money_state(db, settings)
        rows = db.execute(select(Expense).order_by(Expense.id.desc()).limit(10)).scalars().all()
        lines = [
            "EXPENSES",
            f"Operating: {_money(state.operating_expenses_cents, state.currency)}",
            f"AI: {_money(state.ai_costs_cents, state.currency)}",
            f"Infrastructure: {_money(state.infrastructure_cents, state.currency)}",
        ]
        for e in rows:
            lines.append(f"#{e.id} {e.category} {_money(e.amount_cents)} {e.description[:40]}")
        return "\n".join(lines)
    if command == "/profit":
        state = finance.money_state(db, settings)
        return (
            f"PROFIT\nNet profit: {_money(state.net_profit_cents, state.currency)}\n"
            f"Taxes set aside: {_money(state.taxes_cents, state.currency)}\n"
            f"Available cash: {_money(state.available_cash_cents, state.currency)}\n"
            f"Distributable to owner: {_money(state.distributable_to_owner_cents, state.currency)}"
        )
    if command == "/budget":
        b = finance.budget_snapshot(db, settings)
        policy = b["policy"]
        policy_text = (
            f"owner {policy['owner_pct']}%, reserve {policy['reserve_pct']}%, "
            f"reinvest {policy['reinvest_pct']}%, innovation {policy['innovation_pct']}%"
            if policy
            else "no approved policy"
        )
        return (
            "BUDGET\n"
            f"Available cash: {_money(b['available_cash_cents'])}\n"
            f"Reserve floor: {_money(b['reserved_cents'])}\n"
            f"Spendable above reserve: {_money(b['spendable_above_reserve_cents'])}\n"
            f"Automatic spend limit: {_money(b['auto_spend_limit_cents'])} "
            f"({'enabled' if b['auto_spend_enabled'] else 'disabled'})\n"
            f"AI budget left this month: {_money(b['ai_budget_remaining_cents'])}\n"
            f"Profit policy: {policy_text}"
        )
    if command == "/customers":
        customers = db.execute(select(Customer).order_by(Customer.id.desc()).limit(20)).scalars().all()
        if not customers:
            return "No customers yet."
        return "CUSTOMERS\n" + "\n".join(f"#{c.id} {c.name} <{c.email}>" for c in customers)
    if command == "/sales":
        orders = db.execute(select(Order).order_by(Order.id.desc()).limit(15)).scalars().all()
        payments = db.execute(select(Payment).order_by(Payment.id.desc()).limit(10)).scalars().all()
        lines = ["SALES"]
        for o in orders:
            lines.append(f"#{o.id} {o.reference} {o.status} {_money(o.amount_cents, o.currency)}")
        lines.append("PAYMENTS")
        for p in payments:
            lines.append(f"#{p.id} {p.provider} {p.status} {_money(p.amount_cents, p.currency)} fee {_money(p.fee_cents)}")
        return "\n".join(lines)
    if command == "/tasks":
        rows = db.execute(
            select(TaskRecord).where(TaskRecord.status.in_(("queued", "running", "blocked"))).order_by(TaskRecord.priority).limit(20)
        ).scalars().all()
        if not rows:
            return "No open tasks."
        return "TASKS\n" + "\n".join(
            f"#{t.id} [{t.status}] {t.assigned_to}: {t.title[:70]}" for t in rows
        )
    if command == "/logs":
        entries = audit.verify_chain(db)
        rows = db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(12)).scalars().all()
        lines = [f"AUDIT CHAIN: {'ok' if entries[0] else 'BROKEN'} ({entries[1]})"]
        for r in rows:
            lines.append(f"#{r.id} {r.actor} {r.action} {r.entity}:{r.entity_id}")
        return "\n".join(lines)
    if command == "/report":
        return _report(db, settings)
    if command == "/pause":
        finance.set_setting(db, "autonomous_paused", "1")
        audit.record(db, actor=actor, action="system.paused", entity="company", data={})
        db.commit()
        notifications.notify(db, "System paused by the owner. New non-essential tasks will not start.", sender)
        return "System paused. Open tasks stay queued. Use /resume to continue."
    if command == "/resume":
        finance.set_setting(db, "autonomous_paused", "0")
        audit.record(db, actor=actor, action="system.resumed", entity="company", data={})
        db.commit()
        notifications.notify(db, "System resumed by the owner.", sender)
        return "System resumed."
    if command == "/shutdown":
        finance.set_setting(db, "autonomous_paused", "1")
        audit.record(db, actor=actor, action="system.shutdown", entity="company", data={})
        db.commit()
        notifications.notify(db, "Graceful shutdown requested. No new tasks will start. Containers can be stopped.", sender)
        return "Graceful shutdown: scheduling stopped, data saved. Stop containers when ready."
    if command == "/services":
        rows = db.execute(select(ServiceRequirement).order_by(ServiceRequirement.id.desc()).limit(20)).scalars().all()
        cov = acquisition.coverage(db, settings)
        lines = ["SERVICES", "Coverage: " + ", ".join(f"{k}={'yes' if v else 'no'}" for k, v in cov.items())]
        for r in rows:
            lines.append(f"#{r.id} {r.name} [{r.status}] cost {_money(r.estimated_cost_cents)}")
        return "\n".join(lines)
    if command == "/owner_requests":
        rows = owner_requests.pending(db)
        if not rows:
            return "No pending owner requests."
        return "OWNER REQUESTS\n" + "\n".join(
            f"{r.reference} | {r.service} | requested by {r.requested_by}" for r in rows
        )
    if command == "/owner_approve":
        if not argument:
            return "Use: /owner_approve REF"
        try:
            request = owner_requests.resolve(db, argument, approve=True, sender=sender)
            db.commit()
            return f"Approved {request.reference}. Related tasks resumed."
        except ValueError as exc:
            return f"Cannot approve: {exc}"
    if command == "/owner_reject":
        if not argument:
            return "Use: /owner_reject REF"
        try:
            request = owner_requests.resolve(db, argument, approve=False, sender=sender)
            db.commit()
            return f"Rejected {request.reference}."
        except ValueError as exc:
            return f"Cannot reject: {exc}"
    if command == "/policy_approve":
        try:
            policy = finance.approve_policy(db, int(argument), approved_by=actor)
            db.commit()
        except (ValueError, TypeError) as exc:
            return f"Cannot approve policy: {exc}"
        return (
            f"Policy #{policy.id} approved: owner {policy.owner_pct}%, reserve {policy.reserve_pct}%, "
            f"reinvest {policy.reinvest_pct}%, innovation {policy.innovation_pct}%."
        )
    if command == "/project_approve":
        try:
            project = portfolio.approve_project(db, int(argument), settings=settings)
            db.commit()
        except (ValueError, TypeError, finance.SpendingError) as exc:
            return f"Cannot approve project: {exc}"
        return f"Project #{project.id} approved with a budget of {_money(project.budget_cents)}."
    if command == "/project_stop":
        try:
            project = portfolio.stop(db, int(argument), "Stopped by the owner", actor=actor)
            db.commit()
        except (ValueError, TypeError) as exc:
            return f"Cannot stop project: {exc}"
        return f"Project #{project.id} stopped."
    if command == "/withdraw":
        try:
            amount = int(round(float(argument.replace(",", "")) * 100))
            withdrawal = finance.request_withdrawal(db, amount)
            db.commit()
        except (ValueError, TypeError) as exc:
            return f"Cannot request withdrawal: {exc}"
        return (
            f"Withdrawal request #{withdrawal.id} for {_money(amount)} recorded.\n"
            "The system does not move money. Make the transfer from the business account, then confirm with "
            f"/confirm_withdrawal {withdrawal.id}."
        )
    if command == "/withdrawals":
        state = finance.money_state(db, settings)
        rows = db.execute(select(Withdrawal).order_by(Withdrawal.id.desc()).limit(10)).scalars().all()
        lines = [
            "WITHDRAWALS",
            f"Distributable to owner: {_money(state.distributable_to_owner_cents, state.currency)}",
            f"Owner share paid: {_money(state.owner_distributions_paid_cents, state.currency)}",
        ]
        for w in rows:
            lines.append(f"#{w.id} {w.status} {_money(w.amount_cents)}")
        return "\n".join(lines)
    if command == "/confirm_withdrawal":
        try:
            withdrawal = finance.confirm_withdrawal(db, int(argument))
            db.commit()
        except (ValueError, TypeError) as exc:
            return f"Cannot confirm: {exc}"
        return f"Withdrawal #{withdrawal.id} marked paid."
    if command == "/improvements":
        from ..models import Improvement

        rows = db.execute(select(Improvement).order_by(Improvement.id.desc()).limit(10)).scalars().all()
        if not rows:
            return "No improvement proposals."
        return "IMPROVEMENTS\n" + "\n".join(
            f"#{i.id} [{i.status}] {i.title[:80]}" for i in rows
        )
    if command == "/help":
        return HELP
    return _chat(db, argument or text, settings, ai)


def _report(db: Session, settings: Settings) -> str:
    state = finance.money_state(db, settings)
    projects = portfolio.summary(db)
    policy = finance.active_policy(db)
    last_runs = db.execute(select(LifecycleRun).order_by(LifecycleRun.id.desc()).limit(3)).scalars().all()
    return (
        "FULL REPORT\n\n"
        f"Gross revenue: {_money(state.gross_revenue_cents, state.currency)}\n"
        f"Refunds: {_money(state.refunds_cents)}\n"
        f"Fees: {_money(state.fees_cents)}\n"
        f"Operating expenses: {_money(state.operating_expenses_cents)}\n"
        f"AI costs: {_money(state.ai_costs_cents)}\n"
        f"Infrastructure: {_money(state.infrastructure_cents)}\n"
        f"Taxes: {_money(state.taxes_cents)}\n"
        f"Net profit: {_money(state.net_profit_cents)}\n"
        f"Available cash: {_money(state.available_cash_cents)}\n"
        f"Distributable to owner: {_money(state.distributable_to_owner_cents)}\n\n"
        f"Projects: {projects['active']} active / {projects['total']} total\n"
        f"Profit policy: {'approved' if policy else 'not approved'}\n"
        f"Loops: {', '.join(sorted({r.loop for r in last_runs})) or 'none yet'}\n"
        f"Generated: {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}"
    )


def _chat(db: Session, message: str, settings: Settings, ai: ProviderManager | None) -> str:
    manager = ai or get_manager(settings)
    state = finance.money_state(db, settings)
    context = (
        f"Company: {settings.company_name}. Available cash {state.available_cash_cents/100:.2f} "
        f"{state.currency}. Revenue {state.gross_revenue_cents/100:.2f}. "
        f"Net profit {state.net_profit_cents/100:.2f}. "
        f"Autonomous mode {'paused' if _paused(db) else 'running'}."
    )
    result = manager.complete(
        db,
        agent_slug="ceo",
        task_kind="owner_chat",
        messages=[
            {
                "role": "system",
                "content": (
                    "You are the CEO agent of an autonomous digital business. Reply to the owner in the "
                    "language they used. Be brief and factual. Use only the context given. Never claim a "
                    "payment is confirmed unless the ledger says so. Never reveal secrets. If a request "
                    "needs money movement, identity checks or contracts, say the owner must act in the "
                    "dashboard or bank. Context: " + context
                ),
            },
            {"role": "user", "content": message},
        ],
        max_tokens=500,
    )
    if not result.ok:
        return (
            "The AI provider is not available, so I cannot answer freely right now.\n"
            f"Reason: {result.error}\nUse /status, /budget or /report for live data."
        )
    db.commit()
    return result.text.strip()[:3800]
