"""Finance API: budget, expenses, policy, withdrawals, reconciliation."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_db
from ..deps import require_owner
from ..models import Expense, Payment, ProfitPolicy, Withdrawal
from ..schemas import ExpenseCreate, PolicyApproval, PolicyProposal, WithdrawalCreate
from ..services import finance, payments

router = APIRouter(prefix="/api/finance", tags=["finance"], dependencies=[Depends(require_owner)])


@router.get("/budget")
def budget(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return finance.budget_snapshot(db, settings)


@router.get("/money")
def money(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    state = finance.money_state(db, settings)
    return state.__dict__


@router.get("/revenue")
def revenue(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    rows = db.execute(select(Payment).order_by(Payment.id.desc()).limit(100)).scalars().all()
    return {
        "gross_revenue_cents": finance.gross_revenue_cents(db),
        "refunds_cents": finance.refunds_cents(db),
        "fees_cents": finance.fees_cents(db),
        "payments": [
            {
                "id": p.id,
                "order_id": p.order_id,
                "provider": p.provider,
                "status": p.status,
                "amount_cents": p.amount_cents,
                "fee_cents": p.fee_cents,
                "currency": p.currency,
                "confirmed_at": p.confirmed_at.isoformat() if p.confirmed_at else None,
                "settled_at": p.settled_at.isoformat() if p.settled_at else None,
            }
            for p in rows
        ],
    }


@router.get("/expenses")
def expenses(db: Session = Depends(get_db)):
    rows = db.execute(select(Expense).order_by(Expense.id.desc()).limit(200)).scalars().all()
    return [
        {
            "id": e.id,
            "category": e.category,
            "amount_cents": e.amount_cents,
            "description": e.description,
            "agent_slug": e.agent_slug,
            "status": e.status,
            "created_at": e.created_at.isoformat(),
        }
        for e in rows
    ]


@router.post("/expenses", status_code=201)
def add_expense(body: ExpenseCreate, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    try:
        expense = finance.spend(
            db,
            actor="owner",
            category=body.category,
            amount_cents=body.amount_cents,
            description=body.description,
            project_id=body.project_id,
            settings=settings,
            owner_approved=True,
        )
        db.commit()
    except finance.SpendingError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": expense.id, "status": expense.status}


@router.get("/profit")
def profit(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    state = finance.money_state(db, settings)
    return {
        "gross_revenue_cents": state.gross_revenue_cents,
        "refunds_cents": state.refunds_cents,
        "fees_cents": state.fees_cents,
        "operating_expenses_cents": state.operating_expenses_cents,
        "ai_costs_cents": state.ai_costs_cents,
        "infrastructure_cents": state.infrastructure_cents,
        "taxes_cents": state.taxes_cents,
        "net_profit_cents": state.net_profit_cents,
        "available_cash_cents": state.available_cash_cents,
        "distributable_to_owner_cents": state.distributable_to_owner_cents,
    }


@router.get("/policy")
def policy(db: Session = Depends(get_db)):
    rows = db.execute(select(ProfitPolicy).order_by(ProfitPolicy.id.desc())).scalars().all()
    return [
        {
            "id": p.id,
            "owner_pct": p.owner_pct,
            "reserve_pct": p.reserve_pct,
            "reinvest_pct": p.reinvest_pct,
            "innovation_pct": p.innovation_pct,
            "active": p.active,
            "approved_by_owner": p.approved_by_owner,
        }
        for p in rows
    ]


@router.post("/policy", status_code=201)
def propose_policy(body: PolicyProposal, db: Session = Depends(get_db)):
    try:
        proposed = finance.propose_policy(
            db,
            owner_pct=body.owner_pct,
            reserve_pct=body.reserve_pct,
            reinvest_pct=body.reinvest_pct,
            innovation_pct=body.innovation_pct,
            actor="owner",
        )
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": proposed.id, "active": False}


@router.post("/policy/approve")
def approve_policy(body: PolicyApproval, db: Session = Depends(get_db)):
    try:
        approved = finance.approve_policy(db, body.policy_id)
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": approved.id, "active": approved.active}


@router.get("/withdrawals")
def withdrawals(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    state = finance.money_state(db, settings)
    rows = db.execute(select(Withdrawal).order_by(Withdrawal.id.desc())).scalars().all()
    return {
        "distributable_to_owner_cents": state.distributable_to_owner_cents,
        "paid_cents": state.owner_distributions_paid_cents,
        "items": [
            {"id": w.id, "amount_cents": w.amount_cents, "status": w.status, "created_at": w.created_at.isoformat()}
            for w in rows
        ],
    }


@router.post("/withdrawals", status_code=201)
def request_withdrawal(body: WithdrawalCreate, db: Session = Depends(get_db)):
    try:
        withdrawal = finance.request_withdrawal(db, body.amount_cents, body.note)
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": withdrawal.id, "status": withdrawal.status}


@router.post("/withdrawals/{withdrawal_id}/confirm")
def confirm_withdrawal(withdrawal_id: int, db: Session = Depends(get_db)):
    try:
        withdrawal = finance.confirm_withdrawal(db, withdrawal_id)
        db.commit()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": withdrawal.id, "status": withdrawal.status}


@router.post("/payments/{payment_id}/settle")
def settle(payment_id: int, db: Session = Depends(get_db)):
    try:
        payment = payments.mark_settled(db, payment_id)
        db.commit()
    except payments.PaymentError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"id": payment.id, "status": payment.status}
