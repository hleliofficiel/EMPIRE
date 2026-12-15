"""Multi-business portfolio: projects with their own budgets and P&L."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import Order, Payment, Product, Project
from . import audit, finance

PROJECT_ACTIVE = ("approved", "building", "testing", "live", "improving")
PROJECT_CLOSED = ("stopped", "failed")


def create_project(
    db: Session,
    *,
    name: str,
    slug: str,
    description: str = "",
    owner_agent: str = "ceo",
    opportunity_id: int | None = None,
    budget_cents: int = 0,
    target_revenue_cents: int = 0,
    success_criteria: str = "",
    kill_criteria: str = "",
    actor: str = "strategy",
) -> Project:
    existing = db.execute(select(Project).where(Project.slug == slug)).scalar_one_or_none()
    if existing is not None:
        return existing
    project = Project(
        name=name[:200],
        slug=slug[:120],
        description=description,
        owner_agent=owner_agent,
        opportunity_id=opportunity_id,
        budget_cents=budget_cents,
        target_revenue_cents=target_revenue_cents,
        success_criteria=success_criteria,
        kill_criteria=kill_criteria,
        status="proposed",
    )
    db.add(project)
    db.flush()
    audit.record(
        db,
        actor=actor,
        action="project.created",
        entity="project",
        entity_id=project.id,
        data={"name": name, "budget_cents": budget_cents, "opportunity_id": opportunity_id},
    )
    return project


def approve_project(
    db: Session, project_id: int, *, approved_budget_cents: int | None = None, settings: Settings | None = None
) -> Project:
    settings = settings or get_settings()
    project = db.get(Project, project_id)
    if project is None:
        raise ValueError("project not found")
    budget = approved_budget_cents if approved_budget_cents is not None else project.budget_cents
    state = finance.money_state(db, settings)
    if budget > state.available_cash_cents - settings.min_reserve_cents:
        raise finance.SpendingError("project budget exceeds available cash above the reserve")
    project.budget_cents = budget
    project.status = "approved"
    audit.record(
        db,
        actor="owner",
        action="project.approved",
        entity="project",
        entity_id=project.id,
        data={"budget_cents": budget},
    )
    db.flush()
    return project


def launch(db: Session, project_id: int, actor: str = "ceo") -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise ValueError("project not found")
    products = db.execute(select(Product).where(Product.project_id == project.id)).scalars().all()
    if not products:
        raise ValueError("a project needs at least one product before launch")
    if not any(p.status in ("ready", "on_sale") for p in products):
        raise ValueError("a product must be ready before launch")
    project.status = "live"
    project.launched_at = datetime.now(timezone.utc)
    audit.record(
        db,
        actor=actor,
        action="project.launched",
        entity="project",
        entity_id=project.id,
        data={"products": [p.slug for p in products]},
    )
    db.flush()
    return project


def stop(db: Session, project_id: int, reason: str, actor: str = "ceo") -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise ValueError("project not found")
    project.status = "stopped"
    project.stop_reason = reason
    project.stopped_at = datetime.now(timezone.utc)
    audit.record(
        db,
        actor=actor,
        action="project.stopped",
        entity="project",
        entity_id=project.id,
        data={"reason": reason},
    )
    db.flush()
    return project


def project_revenue_cents(db: Session, project_id: int) -> int:
    product_ids = [
        p.id
        for p in db.execute(select(Product).where(Product.project_id == project_id)).scalars().all()
    ]
    if not product_ids:
        return 0
    orders = db.execute(
        select(Order.id).where(Order.product_id.in_(product_ids), Order.status == "paid")
    ).scalars().all()
    if not orders:
        return 0
    total = db.execute(
        select(Payment.amount_cents).where(
            Payment.order_id.in_(orders), Payment.status.in_(("confirmed", "settled"))
        )
    ).scalars().all()
    return int(sum(total))


def sync_revenue(db: Session) -> None:
    for project in db.execute(select(Project)).scalars().all():
        project.revenue_cents = project_revenue_cents(db, project.id)
    db.flush()


def evaluate(db: Session, *, min_revenue_cents: int = 0) -> list[dict]:
    """Return projects that meet their kill criteria and should stop."""
    decisions = []
    for project in db.execute(select(Project).where(Project.status == "live")).scalars().all():
        revenue = project_revenue_cents(db, project.id)
        project.revenue_cents = revenue
        if project.budget_cents and project.spent_cents >= project.budget_cents and revenue == 0:
            decisions.append(
                {"project_id": project.id, "action": "stop", "reason": "budget spent with no revenue"}
            )
        elif project.target_revenue_cents and revenue < min_revenue_cents:
            continue
    db.flush()
    return decisions


def summary(db: Session) -> dict:
    projects = db.execute(select(Project)).scalars().all()
    active = [p for p in projects if p.status in PROJECT_ACTIVE]
    closed = [p for p in projects if p.status in PROJECT_CLOSED]
    return {
        "total": len(projects),
        "active": len(active),
        "closed": len(closed),
        "by_status": {status: sum(1 for p in projects if p.status == status) for status in set(p.status for p in projects)},
        "revenue_cents": sum(p.revenue_cents for p in projects),
        "spent_cents": sum(p.spent_cents for p in projects),
        "active_projects": [
            {
                "id": p.id,
                "name": p.name,
                "status": p.status,
                "budget_cents": p.budget_cents,
                "spent_cents": p.spent_cents,
                "revenue_cents": p.revenue_cents,
            }
            for p in active
        ],
    }
