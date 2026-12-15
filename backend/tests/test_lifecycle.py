"""Startup sequence and idempotent loops."""
from __future__ import annotations

from sqlalchemy import select

from app.models import AgentRecord, EmailAccount, TaskRecord
from app.services import finance, lifecycle


def test_startup_registers_agents_identities_and_tasks(db, settings):
    result = lifecycle.startup(db, settings)
    assert result["checks"]["agents_registered"] == 10
    assert len(result["agents"]) == 10

    agents = db.execute(select(AgentRecord)).scalars().all()
    assert len(agents) == 10

    emails = db.execute(select(EmailAccount)).scalars().all()
    assert len(emails) == 10
    assert all(address.address.endswith("@" + settings.company_domain) for address in emails)

    queued = db.execute(select(TaskRecord).where(TaskRecord.status == "queued")).scalars().all()
    kinds = {task.kind for task in queued}
    assert {"discover_opportunities", "budget_review", "audit_review"}.issubset(kinds)

    assert "SYSTEM STARTED" in result["summary"]


def test_ensure_started_runs_once(db, settings):
    enabled = settings.model_copy(update={"autonomous_enabled": True})
    first = lifecycle.ensure_started(db, enabled)
    assert first is not None
    second = lifecycle.ensure_started(db, enabled)
    assert second is None
    assert finance.get_setting(db, "startup_completed")


def test_daily_loop_is_idempotent_per_day(db, settings):
    first = lifecycle.run_daily(db, settings)
    assert first["status"] == "done"
    second = lifecycle.run_daily(db, settings)
    assert second["status"] == "skipped"


def test_company_status_reports_real_numbers(db, settings):
    from app.services import payments
    from app.models import Customer, Order
    from app.security import hash_password

    customer = Customer(email="status@example.com", password_hash=hash_password("password123"))
    db.add(customer)
    db.flush()
    order = Order(reference="ORD-STATUS", customer_id=customer.id, amount_cents=1500, currency="USD")
    db.add(order)
    db.flush()
    payments.confirm_payment(db, order=order, provider="stripe", external_id="evt_status", amount_cents=1500)
    db.commit()

    status = lifecycle.company_status(db, settings)
    assert status["finance"]["gross_revenue_cents"] == 1500
    assert status["finance"]["net_profit_cents"] == 1500 - order_fee(1500)


def order_fee(amount: int) -> int:
    return int(round(amount * 0.029)) + 30
