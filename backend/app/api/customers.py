"""Customer portal and public storefront."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_db
from ..deps import require_customer
from ..models import Customer, Order, Payment, Product, SupportTicket
from ..schemas import CheckoutRequest, OrderCreate, SupportTicket as SupportTicketBody
from ..services import audit, payments, tasks

router = APIRouter(prefix="/api", tags=["portal"])


@router.get("/store/products")
def store_products(db: Session = Depends(get_db)):
    rows = db.execute(
        select(Product).where(Product.status.in_(("ready", "on_sale"))).order_by(Product.id.desc())
    ).scalars().all()
    return [
        {
            "id": p.id,
            "slug": p.slug,
            "name": p.name,
            "description": p.description,
            "price_cents": p.price_cents,
            "currency": p.currency,
            "delivery_url": p.delivery_url,
        }
        for p in rows
    ]


_SITE_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,80}$")


@router.get("/sites/{slug}", response_class=HTMLResponse)
def serve_site(slug: str, settings: Settings = Depends(get_settings)):
    """Serve a generated product page. Only the page file is exposed."""
    if not _SITE_SLUG.match(slug):
        raise HTTPException(status_code=404, detail="not found")
    path = (settings.data_path / "sandbox" / slug / "index.html")
    if not path.exists():
        raise HTTPException(status_code=404, detail="site not found")
    return HTMLResponse(content=path.read_text(encoding="utf-8"))


def _customer(db: Session, payload: dict) -> Customer:
    customer = db.execute(select(Customer).where(Customer.email == payload["sub"])).scalar_one_or_none()
    if customer is None:
        raise HTTPException(status_code=404, detail="customer not found")
    return customer


@router.post("/portal/orders", status_code=201)
def create_order(
    body: OrderCreate,
    payload: dict = Depends(require_customer),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    customer = _customer(db, payload)
    product = db.get(Product, body.product_id)
    if product is None or product.status not in ("ready", "on_sale"):
        raise HTTPException(status_code=404, detail="product not available")
    amount = product.price_cents * body.quantity
    order = Order(
        reference=f"ORD-{int(datetime.now(timezone.utc).timestamp())}-{customer.id}-{product.id}",
        customer_id=customer.id,
        product_id=product.id,
        description=f"{product.name} x{body.quantity}"[:300],
        amount_cents=amount,
        currency=product.currency,
        status="pending",
    )
    db.add(order)
    db.flush()
    audit.record(
        db,
        actor=f"customer:{customer.id}",
        action="order.created",
        entity="order",
        entity_id=order.id,
        data={"amount_cents": amount, "product_id": product.id},
    )
    db.commit()
    return {"id": order.id, "reference": order.reference, "amount_cents": amount, "status": order.status}


@router.get("/portal/orders")
def my_orders(payload: dict = Depends(require_customer), db: Session = Depends(get_db)):
    customer = _customer(db, payload)
    rows = db.execute(select(Order).where(Order.customer_id == customer.id).order_by(Order.id.desc())).scalars()
    return [
        {
            "id": o.id,
            "reference": o.reference,
            "description": o.description,
            "amount_cents": o.amount_cents,
            "currency": o.currency,
            "status": o.status,
            "created_at": o.created_at.isoformat(),
            "paid_at": o.paid_at.isoformat() if o.paid_at else None,
        }
        for o in rows
    ]


@router.post("/portal/orders/{order_id}/checkout")
def checkout(
    order_id: int,
    body: CheckoutRequest,
    payload: dict = Depends(require_customer),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    customer = _customer(db, payload)
    order = db.get(Order, order_id)
    if order is None or order.customer_id != customer.id:
        raise HTTPException(status_code=404, detail="order not found")
    try:
        link = payments.create_checkout_link(db, order, base_url=body.base_url or settings.public_base_url, settings=settings)
        db.commit()
    except payments.PaymentError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return link


@router.get("/portal/invoices")
def invoices(payload: dict = Depends(require_customer), db: Session = Depends(get_db)):
    customer = _customer(db, payload)
    orders = db.execute(select(Order).where(Order.customer_id == customer.id).order_by(Order.id.desc())).scalars().all()
    invoices = []
    for order in orders:
        payments_rows = db.execute(select(Payment).where(Payment.order_id == order.id)).scalars().all()
        invoices.append(
            {
                "reference": order.reference,
                "description": order.description,
                "amount_cents": order.amount_cents,
                "currency": order.currency,
                "order_status": order.status,
                "payments": [
                    {"id": p.id, "status": p.status, "fee_cents": p.fee_cents, "provider": p.provider}
                    for p in payments_rows
                ],
            }
        )
    return invoices


@router.post("/portal/support", status_code=201)
def support(
    body: SupportTicketBody,
    payload: dict = Depends(require_customer),
    db: Session = Depends(get_db),
):
    customer = _customer(db, payload)
    ticket = SupportTicket(
        customer_id=customer.id,
        order_reference=(body.order_reference or "")[:40],
        question=body.question[:4000],
        status="open",
    )
    db.add(ticket)
    db.flush()
    task = tasks.enqueue(
        db,
        title=f"Answer customer question from {customer.email}",
        assigned_to="support",
        kind="answer_ticket",
        payload={"question": body.question, "customer_id": customer.id, "ticket_id": ticket.id},
        created_by="portal",
        priority=2,
    )
    ticket.task_id = task.id
    db.commit()
    return {"ticket_id": ticket.id, "task_id": task.id, "status": ticket.status}


@router.get("/portal/support")
def my_tickets(payload: dict = Depends(require_customer), db: Session = Depends(get_db)):
    customer = _customer(db, payload)
    rows = db.execute(
        select(SupportTicket).where(SupportTicket.customer_id == customer.id).order_by(SupportTicket.id.desc())
    ).scalars()
    return [
        {
            "id": t.id,
            "question": t.question,
            "answer": t.answer,
            "status": t.status,
            "created_at": t.created_at.isoformat(),
            "answered_at": t.answered_at.isoformat() if t.answered_at else None,
        }
        for t in rows
    ]
