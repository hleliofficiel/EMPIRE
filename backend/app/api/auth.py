"""Owner and customer authentication."""
from __future__ import annotations

import hmac
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_db
from ..deps import require_customer, require_owner
from ..models import Customer
from ..schemas import CustomerLogin, CustomerRegister, OwnerLogin
from ..security import create_token, hash_password, verify_password
from ..services import audit

router = APIRouter(prefix="/api/auth", tags=["auth"])

_attempts: dict[str, list[float]] = {}
WINDOW_SECONDS = 300
MAX_ATTEMPTS = 8


def _rate_limit(key: str) -> None:
    from ..config import get_settings

    if get_settings().environment == "test":
        return
    now = time.time()
    bucket = [t for t in _attempts.get(key, []) if now - t < WINDOW_SECONDS]
    if len(bucket) >= MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="too many attempts, wait a few minutes")
    bucket.append(now)
    _attempts[key] = bucket


@router.post("/owner/login")
def owner_login(body: OwnerLogin, request: Request, settings: Settings = Depends(get_settings)):
    ip = request.client.host if request.client else "unknown"
    _rate_limit(f"owner:{ip}")
    if not settings.owner_password:
        raise HTTPException(status_code=503, detail="owner password is not configured")
    if not hmac.compare_digest(body.password, settings.owner_password):
        raise HTTPException(status_code=401, detail="wrong password")
    token = create_token(subject=settings.owner_email, role="owner")
    return {"access_token": token, "token_type": "bearer", "role": "owner", "name": settings.owner_display_name}


@router.get("/owner/me")
def owner_me(payload: dict = Depends(require_owner), settings: Settings = Depends(get_settings)):
    return {"email": payload["sub"], "role": "owner", "name": settings.owner_display_name}


@router.post("/customers/register", status_code=201)
def register(body: CustomerRegister, db: Session = Depends(get_db)):
    exists = db.execute(select(Customer).where(Customer.email == body.email.lower())).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail="email already registered")
    customer = Customer(
        email=body.email.lower(), name=body.name[:200], password_hash=hash_password(body.password)
    )
    db.add(customer)
    db.flush()
    audit.record(db, actor=f"customer:{customer.id}", action="customer.registered", entity="customer", entity_id=customer.id)
    db.commit()
    token = create_token(subject=customer.email, role="customer", ttl_minutes=1440)
    return {"access_token": token, "token_type": "bearer", "role": "customer", "customer_id": customer.id}


@router.post("/customers/login")
def login(body: CustomerLogin, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    _rate_limit(f"customer:{ip}")
    customer = db.execute(select(Customer).where(Customer.email == body.email.lower())).scalar_one_or_none()
    if customer is None or not verify_password(body.password, customer.password_hash):
        raise HTTPException(status_code=401, detail="wrong email or password")
    if not customer.is_active:
        raise HTTPException(status_code=403, detail="account disabled")
    token = create_token(subject=customer.email, role="customer", ttl_minutes=1440)
    return {"access_token": token, "token_type": "bearer", "role": "customer", "customer_id": customer.id}


@router.get("/customers/me")
def me(payload: dict = Depends(require_customer), db: Session = Depends(get_db)):
    customer = db.execute(select(Customer).where(Customer.email == payload["sub"])).scalar_one_or_none()
    if customer is None:
        raise HTTPException(status_code=404, detail="customer not found")
    return {"id": customer.id, "email": customer.email, "name": customer.name}
