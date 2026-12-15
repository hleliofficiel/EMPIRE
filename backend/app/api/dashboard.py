"""Owner dashboard summary (one call for the whole dashboard)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_db
from ..deps import require_owner
from ..models import AgentMessage, AgentRecord, Customer, Order, OwnerRequest, Payment, Project, TaskRecord
from ..services import audit, finance, notifications
from ..services.acquisition import coverage
from ..services.lifecycle import company_status
from ..services.portfolio import summary as portfolio_summary

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/summary")
def summary(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    status = company_status(db, settings)
    state = finance.money_state(db, settings)
    recent_tasks = db.execute(select(TaskRecord).order_by(TaskRecord.id.desc()).limit(10)).scalars().all()
    recent_messages = db.execute(select(AgentMessage).order_by(AgentMessage.id.desc()).limit(10)).scalars().all()
    agents = db.execute(select(AgentRecord).order_by(AgentRecord.id)).scalars().all()
    customers = db.execute(select(func.count(Customer.id))).scalar_one()
    orders = db.execute(select(func.count(Order.id))).scalar_one()
    paid_orders = db.execute(select(func.count(Order.id)).where(Order.status == "paid")).scalar_one()
    pending_requests = db.execute(
        select(func.count(OwnerRequest.id)).where(OwnerRequest.status == "pending")
    ).scalar_one()
    payments_by_status = dict(
        db.execute(select(Payment.status, func.count(Payment.id)).group_by(Payment.status)).all()
    )
    chain_ok, chain_message = audit.verify_chain(db)
    return {
        "status": status,
        "finance": {
            "gross_revenue_cents": state.gross_revenue_cents,
            "refunds_cents": state.refunds_cents,
            "fees_cents": state.fees_cents,
            "operating_expenses_cents": state.operating_expenses_cents,
            "ai_costs_cents": state.ai_costs_cents,
            "infrastructure_cents": state.infrastructure_cents,
            "taxes_cents": state.taxes_cents,
            "net_profit_cents": state.net_profit_cents,
            "available_cash_cents": state.available_cash_cents,
            "reserved_cents": state.reserved_cents,
            "distributable_to_owner_cents": state.distributable_to_owner_cents,
            "currency": state.currency,
        },
        "portfolio": portfolio_summary(db),
        "counts": {
            "customers": int(customers),
            "orders": int(orders),
            "paid_orders": int(paid_orders),
            "owner_requests_pending": int(pending_requests),
        },
        "payments_by_status": {k: int(v) for k, v in payments_by_status.items()},
        "agents": [
            {
                "slug": a.slug,
                "name": a.name,
                "status": a.status,
                "tasks_completed": a.tasks_completed,
                "tasks_failed": a.tasks_failed,
                "performance_score": a.performance_score,
            }
            for a in agents
        ],
        "recent_tasks": [
            {"id": t.id, "title": t.title, "agent": t.assigned_to, "status": t.status, "priority": t.priority}
            for t in recent_tasks
        ],
        "recent_messages": [
            {"sender": m.sender, "recipient": m.recipient, "kind": m.kind, "content": m.content, "at": m.created_at.isoformat()}
            for m in recent_messages
        ],
        "services": coverage(db, settings),
        "audit": {"ok": chain_ok, "message": chain_message},
        "budget": finance.budget_snapshot(db, settings),
    }
