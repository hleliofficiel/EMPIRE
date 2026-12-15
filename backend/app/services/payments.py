"""Revenue management with Stripe and PayPal.

Rules:
* A payment is revenue only after the provider confirms it.
* Cash is "settled" only after bank reconciliation, which the owner does.
* Webhook handling is idempotent (one row per provider event id).
"""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import Order, Payment, WebhookEvent
from . import audit, notifications


class PaymentError(ValueError):
    pass


def compute_fee(amount_cents: int, settings: Settings | None = None) -> int:
    settings = settings or get_settings()
    return int(round(amount_cents * settings.payment_fee_pct / 100.0)) + settings.payment_fee_fixed_cents


def provider_configured(settings: Settings | None = None) -> str | None:
    settings = settings or get_settings()
    if settings.stripe_secret_key:
        return "stripe"
    if settings.paypal_client_id and settings.paypal_client_secret:
        return "paypal"
    return None


# --------------------------------------------------------------------------- #
# Checkout
# --------------------------------------------------------------------------- #
def create_checkout_link(
    db: Session,
    order: Order,
    *,
    base_url: str,
    settings: Settings | None = None,
) -> dict:
    settings = settings or get_settings()
    provider = provider_configured(settings)
    if provider is None:
        raise PaymentError("no payment provider is configured; the owner must add Stripe or PayPal keys")
    if order.status != "pending":
        raise PaymentError(f"order is {order.status}, not pending")

    if provider == "stripe":
        response = httpx.post(
            "https://api.stripe.com/v1/checkout/sessions",
            headers={"Authorization": f"Bearer {settings.stripe_secret_key}"},
            data={
                "mode": "payment",
                "success_url": f"{base_url}/orders?status=success",
                "cancel_url": f"{base_url}/orders?status=cancelled",
                "client_reference_id": order.reference,
                "customer_email": order.customer.email,
                "line_items[0][quantity]": "1",
                "line_items[0][price_data][currency]": order.currency.lower(),
                "line_items[0][price_data][unit_amount]": str(order.amount_cents),
                "line_items[0][price_data][product_data][name]": order.description or "Digital product",
            },
            timeout=30,
        )
        if response.status_code >= 400:
            raise PaymentError(f"stripe error {response.status_code}: {response.text[:300]}")
        data = response.json()
        return {"provider": "stripe", "checkout_url": data["url"], "session_id": data["id"]}

    # PayPal
    base = "https://api-m.sandbox.paypal.com" if settings.paypal_mode == "sandbox" else "https://api-m.paypal.com"
    token_response = httpx.post(
        f"{base}/v1/oauth2/token",
        auth=(settings.paypal_client_id, settings.paypal_client_secret),
        data={"grant_type": "client_credentials"},
        timeout=30,
    )
    if token_response.status_code >= 400:
        raise PaymentError("paypal authentication failed")
    access_token = token_response.json()["access_token"]
    order_response = httpx.post(
        f"{base}/v2/checkout/orders",
        headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
        json={
            "intent": "CAPTURE",
            "purchase_units": [
                {
                    "reference_id": order.reference,
                    "description": (order.description or "Digital product")[:127],
                    "amount": {"currency_code": order.currency, "value": f"{order.amount_cents / 100:.2f}"},
                }
            ],
            "application_context": {
                "return_url": f"{base_url}/orders?status=success&ref={order.reference}",
                "cancel_url": f"{base_url}/orders?status=cancelled",
            },
        },
        timeout=30,
    )
    if order_response.status_code >= 400:
        raise PaymentError(f"paypal error {order_response.status_code}")
    data = order_response.json()
    approve = next((link["href"] for link in data.get("links", []) if link["rel"] == "approve"), None)
    if not approve:
        raise PaymentError("paypal did not return an approval link")
    return {"provider": "paypal", "checkout_url": approve, "session_id": data["id"]}


# --------------------------------------------------------------------------- #
# Webhooks
# --------------------------------------------------------------------------- #
def verify_stripe_signature(payload: bytes, header: str, secret: str, tolerance_seconds: int = 300) -> bool:
    if not secret or not header:
        return False
    try:
        parts = dict(item.split("=", 1) for item in header.split(","))
        timestamp = int(parts["t"])
        signature = parts["v1"]
    except (KeyError, ValueError):
        return False
    now = int(datetime.now(timezone.utc).timestamp())
    if abs(now - timestamp) > tolerance_seconds:
        return False
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def _seen(db: Session, provider: str, event_id: str) -> bool:
    return db.execute(
        select(WebhookEvent).where(WebhookEvent.provider == provider, WebhookEvent.event_id == event_id)
    ).scalar_one_or_none() is not None


def handle_stripe_event(db: Session, payload: dict, settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    event_id = str(payload.get("id", ""))
    if not event_id:
        raise PaymentError("missing event id")
    if _seen(db, "stripe", event_id):
        return {"status": "duplicate"}
    event = WebhookEvent(provider="stripe", event_id=event_id, payload=json.dumps(payload)[:20000])
    db.add(event)
    db.flush()

    event_type = payload.get("type", "")
    if event_type == "checkout.session.completed":
        session = payload.get("data", {}).get("object", {})
        reference = session.get("client_reference_id")
        amount = int(session.get("amount_total", 0))
        session_id = str(session.get("id", ""))
        order = db.execute(select(Order).where(Order.reference == reference)).scalar_one_or_none()
        if order is None:
            raise PaymentError(f"unknown order reference {reference}")
        if amount != order.amount_cents:
            raise PaymentError("amount mismatch between Stripe and the order")
        confirm_payment(
            db,
            order=order,
            provider="stripe",
            external_id=session_id,
            amount_cents=amount,
            settings=settings,
        )
        event.processed = True
        return {"status": "confirmed", "order": order.reference}
    event.processed = True
    return {"status": "ignored", "type": event_type}


def handle_paypal_event(db: Session, payload: dict, settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    event_id = str(payload.get("id", ""))
    if not event_id:
        raise PaymentError("missing event id")
    if _seen(db, "paypal", event_id):
        return {"status": "duplicate"}
    db.add(WebhookEvent(provider="paypal", event_id=event_id, payload=json.dumps(payload)[:20000]))
    db.flush()
    event_type = payload.get("event_type", "")
    if event_type == "PAYMENT.CAPTURE.COMPLETED":
        resource = payload.get("resource", {})
        reference = resource.get("custom_id") or resource.get("invoice_id")
        amount_cents = int(round(float(resource.get("amount", {}).get("value", 0)) * 100))
        order = db.execute(select(Order).where(Order.reference == reference)).scalar_one_or_none()
        if order is None:
            raise PaymentError("unknown order reference")
        confirm_payment(
            db,
            order=order,
            provider="paypal",
            external_id=str(resource.get("id", "")),
            amount_cents=amount_cents,
            settings=settings,
        )
        return {"status": "confirmed", "order": order.reference}
    return {"status": "ignored", "type": event_type}


def confirm_payment(
    db: Session,
    *,
    order: Order,
    provider: str,
    external_id: str,
    amount_cents: int,
    settings: Settings | None = None,
    sender=None,
) -> Payment:
    settings = settings or get_settings()
    existing = db.execute(select(Payment).where(Payment.external_id == external_id)).scalar_one_or_none()
    if existing is not None:
        return existing
    if amount_cents <= 0:
        raise PaymentError("confirmed amount must be positive")
    payment = Payment(
        order_id=order.id,
        provider=provider,
        external_id=external_id,
        amount_cents=amount_cents,
        fee_cents=compute_fee(amount_cents, settings),
        currency=order.currency,
        status="confirmed",
        confirmed_at=datetime.now(timezone.utc),
    )
    db.add(payment)
    order.status = "paid"
    order.paid_at = datetime.now(timezone.utc)
    db.flush()
    audit.record(
        db,
        actor=f"payment:{provider}",
        action="payment.confirmed",
        entity="payment",
        entity_id=payment.id,
        data={
            "order": order.reference,
            "amount_cents": amount_cents,
            "fee_cents": payment.fee_cents,
            "external_id": external_id,
        },
    )
    notifications.notify(
        db,
        f"PAYMENT CONFIRMED\nOrder {order.reference}\nAmount: {amount_cents/100:.2f} {order.currency}\n"
        f"Provider: {provider}\nFee: {payment.fee_cents/100:.2f}\n"
        "This is revenue. Cash is settled after your bank reconciliation.",
        sender,
    )
    return payment


def mark_settled(db: Session, payment_id: int) -> Payment:
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise PaymentError("payment not found")
    if payment.status != "confirmed":
        raise PaymentError(f"payment is {payment.status}")
    payment.status = "settled"
    payment.settled_at = datetime.now(timezone.utc)
    audit.record(
        db,
        actor="owner",
        action="payment.settled",
        entity="payment",
        entity_id=payment.id,
        data={"amount_cents": payment.amount_cents},
    )
    db.flush()
    return payment


def refund(db: Session, payment_id: int, amount_cents: int, reason: str, actor: str = "owner") -> Payment:
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise PaymentError("payment not found")
    if payment.status not in ("confirmed", "settled"):
        raise PaymentError("only confirmed payments can be refunded")
    if amount_cents <= 0 or payment.refunded_cents + amount_cents > payment.amount_cents:
        raise PaymentError("invalid refund amount")
    payment.refunded_cents += amount_cents
    if payment.refunded_cents == payment.amount_cents:
        payment.status = "refunded"
    order = db.get(Order, payment.order_id)
    if order and payment.status == "refunded":
        order.status = "refunded"
    audit.record(
        db,
        actor=actor,
        action="payment.refunded",
        entity="payment",
        entity_id=payment.id,
        data={"amount_cents": amount_cents, "reason": reason},
    )
    db.flush()
    return payment
