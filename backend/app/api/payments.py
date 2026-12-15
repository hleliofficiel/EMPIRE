"""Public payment webhooks and owner checkout helpers."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_db
from ..services import payments

router = APIRouter(prefix="/api/payments", tags=["payments"])


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(default="", alias="Stripe-Signature"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    if not settings.stripe_webhook_secret:
        raise HTTPException(status_code=503, detail="stripe webhook secret is not configured")
    raw = await request.body()
    if not payments.verify_stripe_signature(raw, stripe_signature, settings.stripe_webhook_secret):
        raise HTTPException(status_code=400, detail="invalid signature")
    try:
        payload = json.loads(raw)
        result = payments.handle_stripe_event(db, payload, settings)
        db.commit()
    except payments.PaymentError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@router.post("/webhooks/paypal")
async def paypal_webhook(request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    # PayPal webhook verification is done with the PayPal API in production.
    # Without a configured PayPal account the endpoint refuses events.
    if not (settings.paypal_client_id and settings.paypal_client_secret):
        raise HTTPException(status_code=503, detail="paypal is not configured")
    raw = await request.body()
    try:
        payload = json.loads(raw)
        result = payments.handle_paypal_event(db, payload, settings)
        db.commit()
    except payments.PaymentError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result
