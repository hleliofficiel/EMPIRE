"""Money rules: confirmed revenue only, reserves, budget caps, allocation."""
from __future__ import annotations

import pytest

from app.models import Customer, Order, Payment, Product, Project
from app.security import hash_password
from app.services import finance, payments, portfolio


def _customer(db, email="buyer@example.com") -> Customer:
    customer = Customer(email=email, name="Buyer", password_hash=hash_password("password123"))
    db.add(customer)
    db.flush()
    return customer


def _paid_order(db, amount=20000) -> Payment:
    customer = _customer(db)
    order = Order(
        reference=f"ORD-{amount}",
        customer_id=customer.id,
        description="Test product",
        amount_cents=amount,
        currency="USD",
        status="pending",
    )
    db.add(order)
    db.flush()
    payment = payments.confirm_payment(
        db, order=order, provider="stripe", external_id=f"evt_{amount}", amount_cents=amount
    )
    db.commit()
    return payment


def test_pending_payment_is_not_revenue(db):
    customer = _customer(db)
    order = Order(reference="ORD-1", customer_id=customer.id, amount_cents=5000, currency="USD", status="pending")
    db.add(order)
    db.flush()
    db.add(
        Payment(
            order_id=order.id,
            provider="stripe",
            external_id="pi_pending",
            amount_cents=5000,
            status="pending",
        )
    )
    db.commit()
    state = finance.money_state(db)
    assert state.gross_revenue_cents == 0
    assert state.net_profit_cents == 0
    assert state.available_cash_cents == 100000


def test_confirmed_payment_becomes_revenue_with_fee(db):
    payment = _paid_order(db, amount=20000)
    state = finance.money_state(db)
    expected_fee = int(round(20000 * 0.029)) + 30
    assert payment.fee_cents == expected_fee
    assert state.gross_revenue_cents == 20000
    assert state.fees_cents == expected_fee
    assert state.net_profit_cents == 20000 - expected_fee
    assert state.available_cash_cents == 100000 + 20000 - expected_fee


def test_refund_reduces_profit(db):
    payment = _paid_order(db, amount=10000)
    payments.refund(db, payment.id, 4000, "partial refund")
    db.commit()
    state = finance.money_state(db)
    assert state.refunds_cents == 4000
    assert state.net_profit_cents == 10000 - 4000 - payment.fee_cents


def test_duplicate_payment_confirmation_is_idempotent(db):
    payment = _paid_order(db, amount=7000)
    again = payments.confirm_payment(
        db, order=db.get(Order, payment.order_id), provider="stripe", external_id=f"evt_7000", amount_cents=7000
    )
    db.commit()
    assert again.id == payment.id
    assert finance.gross_revenue_cents(db) == 7000


def test_spend_blocks_when_disabled(db, settings):
    ok, reason = finance.check_spend(db, 1000, category="marketing", settings=settings)
    assert not ok
    assert "disabled" in reason


def test_spend_blocks_above_limit_and_reserve(db, settings):
    over_limit = settings.model_copy(update={"auto_spend_enabled": True, "auto_spend_limit_cents": 5000})
    ok, reason = finance.check_spend(db, 6000, category="marketing", settings=over_limit)
    assert not ok and "owner approval" in reason

    # Available cash 100000, reserve 10000. A spend of 95000 would cross the floor.
    big = settings.model_copy(update={"auto_spend_enabled": True, "auto_spend_limit_cents": 200000})
    ok, reason = finance.check_spend(db, 95000, category="marketing", settings=big)
    assert not ok and "reserve floor" in reason


def test_owner_approved_spend_is_recorded_and_audited(db, settings):
    expense = finance.spend(
        db,
        actor="owner",
        category="infrastructure",
        amount_cents=3000,
        description="VPS invoice",
        settings=settings,
        owner_approved=True,
    )
    db.commit()
    state = finance.money_state(db, settings)
    assert expense.status == "approved"
    assert state.available_cash_cents == 97000
    assert state.infrastructure_cents == 3000

    with pytest.raises(finance.SpendingError):
        finance.spend(
            db,
            actor="finance",
            category="marketing",
            amount_cents=5000,
            description="ads",
            settings=settings,
        )


def test_project_budget_is_enforced(db, settings):
    project = Project(name="P", slug="p", budget_cents=1000, status="approved")
    db.add(project)
    db.flush()
    with pytest.raises(finance.SpendingError):
        finance.spend(
            db,
            actor="owner",
            category="tools",
            amount_cents=2000,
            description="tool",
            project_id=project.id,
            settings=settings,
            owner_approved=True,
        )


def test_profit_split_and_validation():
    from app.models import ProfitPolicy

    policy = ProfitPolicy(owner_pct=40, reserve_pct=20, reinvest_pct=30, innovation_pct=10, id=1)
    allocation = finance.split_profit(10001, policy)
    assert allocation.reserve_cents == 2000
    assert allocation.reinvest_cents == 3000
    assert allocation.innovation_cents == 1000
    assert allocation.owner_cents == 4001  # remainder to the owner
    assert (
        allocation.owner_cents + allocation.reserve_cents + allocation.reinvest_cents + allocation.innovation_cents
        == 10001
    )

    bad = ProfitPolicy(owner_pct=50, reserve_pct=20, reinvest_pct=30, innovation_pct=10, id=2)
    with pytest.raises(ValueError):
        finance.split_profit(1000, bad)


def test_policy_requires_owner_approval_before_allocation(db):
    with pytest.raises(ValueError):
        finance.propose_policy(db, owner_pct=50, reserve_pct=20, reinvest_pct=20, innovation_pct=20)

    policy = finance.propose_policy(db, owner_pct=40, reserve_pct=20, reinvest_pct=30, innovation_pct=10)
    db.commit()
    assert finance.active_policy(db) is None

    _paid_order(db, amount=100000)
    assert finance.record_allocation(db, "2026-01") is None  # no approved policy yet

    finance.approve_policy(db, policy.id)
    db.commit()
    allocation = finance.record_allocation(db, "2026-01")
    assert allocation is not None
    assert allocation.owner_cents == allocation.net_profit_cents * 40 // 100 + (
        allocation.net_profit_cents
        - allocation.net_profit_cents * 40 // 100
        - allocation.net_profit_cents * 20 // 100
        - allocation.net_profit_cents * 30 // 100
        - allocation.net_profit_cents * 10 // 100
    )
    assert finance.active_policy(db).id == policy.id


def test_withdrawal_cannot_exceed_distributable(db):
    from app.models import ProfitPolicy

    policy = ProfitPolicy(owner_pct=100, reserve_pct=0, reinvest_pct=0, innovation_pct=0, active=True, approved_by_owner=True)
    db.add(policy)
    db.flush()
    _paid_order(db, amount=50000)
    allocation = finance.record_allocation(db, "2026-02")
    assert allocation is not None
    assert allocation.owner_cents == allocation.net_profit_cents

    with pytest.raises(ValueError):
        finance.request_withdrawal(db, allocation.owner_cents + 1)

    withdrawal = finance.request_withdrawal(db, allocation.owner_cents)
    db.commit()
    assert withdrawal.status == "requested"
    with pytest.raises(ValueError):
        finance.request_withdrawal(db, allocation.owner_cents)

    finance.confirm_withdrawal(db, withdrawal.id)
    db.commit()
    assert finance.money_state(db).distributable_to_owner_cents == 0
