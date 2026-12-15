"""Finance, budget and profit allocation.

Rules enforced here:
* Only confirmed/settled payments count as revenue.
* No expense can take available cash below the operating reserve.
* Autonomous spending stays inside the per-transaction limit and the budget.
* Every money movement writes an immutable audit entry.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import (
    AiUsage,
    AllocationRecord,
    Expense,
    Order,
    Payment,
    ProfitPolicy,
    Project,
    Setting,
    Withdrawal,
)
from . import audit


class SpendingError(ValueError):
    """Raised when a spend request breaks a money rule."""


# --------------------------------------------------------------------------- #
# Aggregates
# --------------------------------------------------------------------------- #
@dataclass
class MoneyState:
    opening_balance_cents: int
    gross_revenue_cents: int
    refunds_cents: int
    fees_cents: int
    operating_expenses_cents: int
    ai_costs_cents: int
    infrastructure_cents: int
    taxes_cents: int
    net_profit_cents: int
    owner_distributions_paid_cents: int
    available_cash_cents: int
    reserved_cents: int
    distributable_to_owner_cents: int
    currency: str = "USD"
    breakdown: dict = field(default_factory=dict)


def _month_start() -> datetime:
    now = datetime.now(timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def gross_revenue_cents(db: Session) -> int:
    value = db.execute(
        select(func.coalesce(func.sum(Payment.amount_cents), 0)).where(
            Payment.status.in_(("confirmed", "settled"))
        )
    ).scalar_one()
    return int(value or 0)


def refunds_cents(db: Session) -> int:
    value = db.execute(
        select(func.coalesce(func.sum(Payment.refunded_cents), 0)).where(
            Payment.status.in_(("confirmed", "settled", "refunded"))
        )
    ).scalar_one()
    return int(value or 0)


def fees_cents(db: Session) -> int:
    value = db.execute(
        select(func.coalesce(func.sum(Payment.fee_cents), 0)).where(
            Payment.status.in_(("confirmed", "settled", "refunded"))
        )
    ).scalar_one()
    return int(value or 0)


def ai_costs_cents(db: Session) -> int:
    value = db.execute(select(func.coalesce(func.sum(AiUsage.cost_cents), 0))).scalar_one()
    return int(value or 0)


def ai_costs_this_month_cents(db: Session) -> int:
    value = db.execute(
        select(func.coalesce(func.sum(AiUsage.cost_cents), 0)).where(AiUsage.created_at >= _month_start())
    ).scalar_one()
    return int(value or 0)


def expenses_by_category(db: Session) -> dict[str, int]:
    rows = db.execute(
        select(Expense.category, func.coalesce(func.sum(Expense.amount_cents), 0))
        .where(Expense.status.in_(("recorded", "approved")))
        .group_by(Expense.category)
    ).all()
    return {str(category): int(total) for category, total in rows}


def _owner_allocations_cents(db: Session) -> int:
    value = db.execute(select(func.coalesce(func.sum(AllocationRecord.owner_cents), 0))).scalar_one()
    return int(value or 0)


def _withdrawals_cents(db: Session, statuses=("requested", "approved", "paid")) -> int:
    value = db.execute(
        select(func.coalesce(func.sum(Withdrawal.amount_cents), 0)).where(Withdrawal.status.in_(statuses))
    ).scalar_one()
    return int(value or 0)


def money_state(db: Session, settings: Settings | None = None) -> MoneyState:
    settings = settings or get_settings()
    gross = gross_revenue_cents(db)
    refunds = refunds_cents(db)
    fees = fees_cents(db)
    categories = expenses_by_category(db)
    ai = ai_costs_cents(db)
    infra = int(categories.get("infrastructure", 0))
    opex = sum(v for k, v in categories.items() if k not in ("infrastructure", "ai"))
    ai_expenses = int(categories.get("ai", 0))

    pre_tax = gross - refunds - fees - opex - ai - ai_expenses - infra
    taxes = int(round(max(0, pre_tax) * (settings.tax_rate_pct / 100.0)))
    net_profit = pre_tax - taxes

    withdrawals_all = _withdrawals_cents(db)
    available = (
        settings.opening_balance_cents
        + gross
        - refunds
        - fees
        - opex
        - ai
        - ai_expenses
        - infra
        - taxes
        - withdrawals_all
    )
    owner_alloc = _owner_allocations_cents(db)
    distributable = max(0, owner_alloc - withdrawals_all)
    return MoneyState(
        opening_balance_cents=settings.opening_balance_cents,
        gross_revenue_cents=gross,
        refunds_cents=refunds,
        fees_cents=fees,
        operating_expenses_cents=opex + ai_expenses,
        ai_costs_cents=ai + ai_expenses,
        infrastructure_cents=infra,
        taxes_cents=taxes,
        net_profit_cents=net_profit,
        owner_distributions_paid_cents=_withdrawals_cents(db, ("paid",)),
        available_cash_cents=available,
        reserved_cents=settings.min_reserve_cents,
        distributable_to_owner_cents=distributable,
        currency=settings.payment_currency,
        breakdown={
            "non_ai_opex_cents": opex,
            "recorded_ai_expenses_cents": ai_expenses,
            "pending_withdrawals_cents": _withdrawals_cents(db, ("requested", "approved")),
            "owner_allocations_cents": owner_alloc,
        },
    )


# --------------------------------------------------------------------------- #
# Spending
# --------------------------------------------------------------------------- #
def check_spend(
    db: Session,
    amount_cents: int,
    *,
    category: str,
    settings: Settings | None = None,
    owner_approved: bool = False,
) -> tuple[bool, str]:
    settings = settings or get_settings()
    if amount_cents <= 0:
        return False, "amount must be positive"
    if amount_cents > settings.auto_spend_limit_cents and not owner_approved:
        return False, (
            f"amount {amount_cents}c exceeds the automatic limit "
            f"{settings.auto_spend_limit_cents}c and needs owner approval"
        )
    if not owner_approved and not settings.auto_spend_enabled:
        return False, "automatic spending is disabled by the owner"
    state = money_state(db, settings)
    if state.available_cash_cents - amount_cents < settings.min_reserve_cents:
        return False, (
            f"spending {amount_cents}c would go below the reserve floor of "
            f"{settings.min_reserve_cents}c (available {state.available_cash_cents}c)"
        )
    if category == "taxes":
        return False, "taxes must be handled by the owner, not spent by agents"
    return True, "ok"


def spend(
    db: Session,
    *,
    actor: str,
    category: str,
    amount_cents: int,
    description: str,
    project_id: int | None = None,
    settings: Settings | None = None,
    owner_approved: bool = False,
) -> Expense:
    ok, reason = check_spend(
        db, amount_cents, category=category, settings=settings, owner_approved=owner_approved
    )
    if not ok:
        audit.record(
            db,
            actor=actor,
            action="expense.rejected",
            entity="expense",
            data={"category": category, "amount_cents": amount_cents, "reason": reason},
        )
        raise SpendingError(reason)

    if project_id:
        project = db.get(Project, project_id)
        if project:
            budget = project.budget_cents
            if budget and project.spent_cents + amount_cents > budget:
                audit.record(
                    db,
                    actor=actor,
                    action="expense.rejected",
                    entity="project",
                    entity_id=project.id,
                    data={"reason": "project budget exceeded", "amount_cents": amount_cents},
                )
                raise SpendingError("project budget exceeded")

    expense = Expense(
        category=category,
        amount_cents=amount_cents,
        description=description,
        project_id=project_id,
        agent_slug=actor,
        status="approved" if owner_approved else "recorded",
        approved_by="owner" if owner_approved else "",
    )
    db.add(expense)
    if project_id:
        project = db.get(Project, project_id)
        if project:
            project.spent_cents += amount_cents
    audit.record(
        db,
        actor=actor,
        action="expense.recorded",
        entity="expense",
        entity_id=expense.id or "",
        data={"category": category, "amount_cents": amount_cents, "description": description},
    )
    db.flush()
    return expense


# --------------------------------------------------------------------------- #
# Profit allocation
# --------------------------------------------------------------------------- #
@dataclass
class Allocation:
    net_profit_cents: int
    owner_cents: int
    reserve_cents: int
    reinvest_cents: int
    innovation_cents: int
    policy_id: int | None

    def as_dict(self) -> dict:
        return {
            "net_profit_cents": self.net_profit_cents,
            "owner_cents": self.owner_cents,
            "reserve_cents": self.reserve_cents,
            "reinvest_cents": self.reinvest_cents,
            "innovation_cents": self.innovation_cents,
            "policy_id": self.policy_id,
        }


def split_profit(net_profit_cents: int, policy: ProfitPolicy) -> Allocation:
    """Split net profit by the policy. The owner receives rounding remainder."""
    if net_profit_cents <= 0:
        return Allocation(0, 0, 0, 0, 0, policy.id)
    total_pct = policy.owner_pct + policy.reserve_pct + policy.reinvest_pct + policy.innovation_pct
    if abs(total_pct - 100.0) > 0.01:
        raise ValueError(f"profit policy percentages must total 100, got {total_pct}")
    reserve = int(net_profit_cents * policy.reserve_pct / 100.0)
    reinvest = int(net_profit_cents * policy.reinvest_pct / 100.0)
    innovation = int(net_profit_cents * policy.innovation_pct / 100.0)
    owner = net_profit_cents - reserve - reinvest - innovation
    return Allocation(net_profit_cents, owner, reserve, reinvest, innovation, policy.id)


def active_policy(db: Session) -> ProfitPolicy | None:
    return db.execute(
        select(ProfitPolicy).where(ProfitPolicy.active.is_(True)).order_by(ProfitPolicy.id.desc())
    ).scalars().first()


def propose_policy(
    db: Session,
    *,
    owner_pct: float,
    reserve_pct: float,
    reinvest_pct: float,
    innovation_pct: float,
    actor: str = "finance",
) -> ProfitPolicy:
    total = owner_pct + reserve_pct + reinvest_pct + innovation_pct
    if abs(total - 100.0) > 0.01:
        raise ValueError(f"percentages must total 100, got {total}")
    if min(owner_pct, reserve_pct, reinvest_pct, innovation_pct) < 0:
        raise ValueError("percentages cannot be negative")
    policy = ProfitPolicy(
        owner_pct=owner_pct,
        reserve_pct=reserve_pct,
        reinvest_pct=reinvest_pct,
        innovation_pct=innovation_pct,
        active=False,
        approved_by_owner=False,
    )
    db.add(policy)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="profit_policy.proposed",
        entity="profit_policy",
        entity_id=policy.id,
        data={
            "owner_pct": policy.owner_pct,
            "reserve_pct": policy.reserve_pct,
            "reinvest_pct": policy.reinvest_pct,
            "innovation_pct": policy.innovation_pct,
        },
    )
    return policy


def approve_policy(db: Session, policy_id: int, approved_by: str = "owner") -> ProfitPolicy:
    policy = db.get(ProfitPolicy, policy_id)
    if policy is None:
        raise ValueError("policy not found")
    for other in db.execute(select(ProfitPolicy).where(ProfitPolicy.active.is_(True))).scalars():
        other.active = False
    policy.active = True
    policy.approved_by_owner = True
    policy.approved_at = datetime.now(timezone.utc)
    audit.record(
        db,
        actor=approved_by,
        action="profit_policy.approved",
        entity="profit_policy",
        entity_id=policy.id,
        data={
            "owner_pct": policy.owner_pct,
            "reserve_pct": policy.reserve_pct,
            "reinvest_pct": policy.reinvest_pct,
            "innovation_pct": policy.innovation_pct,
        },
    )
    return policy


def record_allocation(db: Session, period: str, actor: str = "finance") -> Allocation | None:
    policy = active_policy(db)
    if policy is None:
        return None
    state = money_state(db)
    if state.net_profit_cents <= 0:
        return None
    allocation = split_profit(state.net_profit_cents, policy)
    record = AllocationRecord(
        net_profit_cents=allocation.net_profit_cents,
        owner_cents=allocation.owner_cents,
        reserve_cents=allocation.reserve_cents,
        reinvest_cents=allocation.reinvest_cents,
        innovation_cents=allocation.innovation_cents,
        policy_id=policy.id,
        period=period,
    )
    db.add(record)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="profit.allocation_recorded",
        entity="allocation",
        entity_id=record.id,
        data=allocation.as_dict(),
    )
    return allocation


# --------------------------------------------------------------------------- #
# Withdrawals (owner only)
# --------------------------------------------------------------------------- #
def request_withdrawal(db: Session, amount_cents: int, note: str = "") -> Withdrawal:
    if amount_cents <= 0:
        raise ValueError("amount must be positive")
    state = money_state(db)
    if amount_cents > state.distributable_to_owner_cents:
        raise ValueError(
            f"requested {amount_cents}c but only {state.distributable_to_owner_cents}c is distributable"
        )
    withdrawal = Withdrawal(amount_cents=amount_cents, status="requested", requested_by="owner", note=note)
    db.add(withdrawal)
    db.flush()
    audit.record(
        db,
        actor="owner",
        action="withdrawal.requested",
        entity="withdrawal",
        entity_id=withdrawal.id,
        data={"amount_cents": amount_cents},
    )
    return withdrawal


def confirm_withdrawal(db: Session, withdrawal_id: int) -> Withdrawal:
    """Owner confirms the bank transfer happened. Agents cannot call this."""
    withdrawal = db.get(Withdrawal, withdrawal_id)
    if withdrawal is None:
        raise ValueError("withdrawal not found")
    if withdrawal.status not in ("requested", "approved"):
        raise ValueError(f"cannot confirm a withdrawal in status {withdrawal.status}")
    withdrawal.status = "paid"
    withdrawal.approved_at = datetime.now(timezone.utc)
    audit.record(
        db,
        actor="owner",
        action="withdrawal.paid",
        entity="withdrawal",
        entity_id=withdrawal.id,
        data={"amount_cents": withdrawal.amount_cents},
    )
    return withdrawal


# --------------------------------------------------------------------------- #
# Budget
# --------------------------------------------------------------------------- #
def ai_budget_remaining_cents(db: Session, settings: Settings | None = None) -> int:
    settings = settings or get_settings()
    monthly_cap = int(settings.ai_monthly_budget_usd * 100)
    return max(0, monthly_cap - ai_costs_this_month_cents(db))


def budget_snapshot(db: Session, settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    state = money_state(db, settings)
    policy = active_policy(db)
    allocation = split_profit(state.net_profit_cents, policy) if policy and state.net_profit_cents > 0 else None
    return {
        "currency": state.currency,
        "opening_balance_cents": state.opening_balance_cents,
        "available_cash_cents": state.available_cash_cents,
        "reserved_cents": state.reserved_cents,
        "spendable_above_reserve_cents": max(0, state.available_cash_cents - state.reserved_cents),
        "auto_spend_limit_cents": settings.auto_spend_limit_cents,
        "auto_spend_enabled": settings.auto_spend_enabled,
        "ai_budget_remaining_cents": ai_budget_remaining_cents(db, settings),
        "infrastructure_plan_cents": settings.monthly_infrastructure_cents,
        "net_profit_cents": state.net_profit_cents,
        "distributable_to_owner_cents": state.distributable_to_owner_cents,
        "policy": None
        if policy is None
        else {
            "id": policy.id,
            "owner_pct": policy.owner_pct,
            "reserve_pct": policy.reserve_pct,
            "reinvest_pct": policy.reinvest_pct,
            "innovation_pct": policy.innovation_pct,
            "approved_by_owner": policy.approved_by_owner,
        },
        "allocation": allocation.as_dict() if allocation else None,
        "pending_withdrawals_cents": state.breakdown["pending_withdrawals_cents"],
    }


def flag_low_liquidity(db: Session, settings: Settings | None = None) -> bool:
    """Return True when cash is under the reserve floor (owner must be notified)."""
    settings = settings or get_settings()
    return money_state(db, settings).available_cash_cents < settings.min_reserve_cents


def get_setting(db: Session, key: str, default: str = "") -> str:
    row = db.get(Setting, key)
    return row.value if row else default


def set_setting(db: Session, key: str, value: str) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value
    db.flush()


def pending_orders_count(db: Session) -> int:
    return int(
        db.execute(select(func.count(Order.id)).where(Order.status == "pending")).scalar_one() or 0
    )
