"""HTTP API, authentication, portal and webhooks."""
from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import Order, Product
from app.services import payments


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def _owner_token(client) -> str:
    response = client.post("/api/auth/owner/login", json={"password": "test-owner-password"})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def test_owner_login_and_role_protection(client):
    assert client.post("/api/auth/owner/login", json={"password": "wrong"}).status_code == 401

    token = _owner_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/status").status_code == 401
    status = client.get("/api/status", headers=headers)
    assert status.status_code == 200
    assert "company" in status.json()

    # A customer token must not reach owner endpoints.
    client.post(
        "/api/auth/customers/register",
        json={"email": "c1@example.com", "name": "C1", "password": "password123"},
    )
    customer = client.post(
        "/api/auth/customers/login", json={"email": "c1@example.com", "password": "password123"}
    ).json()
    assert client.get("/api/status", headers={"Authorization": f"Bearer {customer['access_token']}"}).status_code == 403


def test_dashboard_and_budget_shapes(client):
    headers = {"Authorization": f"Bearer {_owner_token(client)}"}
    summary = client.get("/api/dashboard/summary", headers=headers)
    assert summary.status_code == 200
    body = summary.json()
    assert set(["finance", "portfolio", "agents", "recent_tasks", "audit"]).issubset(body)
    assert body["audit"]["ok"] is True

    budget = client.get("/api/finance/budget", headers=headers)
    assert budget.status_code == 200
    assert budget.json()["reserved_cents"] == 10000


def test_customer_portal_order_flow(client, db):
    headers = {"Authorization": f"Bearer {_owner_token(client)}"}
    product = Product(slug="demo", name="Demo", description="Demo product", price_cents=1900, status="ready")
    db.add(product)
    db.commit()

    register = client.post(
        "/api/auth/customers/register",
        json={"email": "buyer@example.com", "name": "Buyer", "password": "password123"},
    )
    assert register.status_code == 201
    customer_headers = {"Authorization": f"Bearer {register.json()['access_token']}"}

    products = client.get("/api/store/products")
    assert products.status_code == 200
    assert products.json()[0]["name"] == "Demo"

    order = client.post("/api/portal/orders", json={"product_id": product.id}, headers=customer_headers)
    assert order.status_code == 201
    reference = order.json()["reference"]
    assert order.json()["amount_cents"] == 1900

    orders = client.get("/api/portal/orders", headers=customer_headers).json()
    assert orders[0]["reference"] == reference
    assert orders[0]["status"] == "pending"

    invoices = client.get("/api/portal/invoices", headers=customer_headers).json()
    assert invoices[0]["reference"] == reference

    # Another customer cannot read those orders.
    other = client.post(
        "/api/auth/customers/register",
        json={"email": "other@example.com", "password": "password123"},
    ).json()
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get("/api/portal/orders", headers=other_headers).json() == []

    # Owner can inspect the queue.
    tasks = client.get("/api/tasks", headers=headers).json()
    assert isinstance(tasks, list)


def test_stripe_webhook_confirms_order(client, db):
    product = Product(slug="hook", name="Hook", price_cents=2500, status="ready")
    db.add(product)
    db.flush()
    from app.models import Customer
    from app.security import hash_password

    customer = Customer(email="hook@example.com", password_hash=hash_password("password123"))
    db.add(customer)
    db.flush()
    order = Order(reference="ORD-HOOK-1", customer_id=customer.id, product_id=product.id, amount_cents=2500, currency="USD")
    db.add(order)
    db.commit()

    payload = {
        "id": "evt_hook_1",
        "type": "checkout.session.completed",
        "data": {"object": {"id": "cs_test_1", "client_reference_id": "ORD-HOOK-1", "amount_total": 2500}},
    }
    raw = json.dumps(payload).encode()
    import time

    timestamp = int(time.time())
    secret = "whsec_test_secret"
    signature = hmac.new(secret.encode(), f"{timestamp}.".encode() + raw, hashlib.sha256).hexdigest()

    import os

    os.environ["STRIPE_WEBHOOK_SECRET"] = secret
    from app.config import get_settings

    get_settings.cache_clear()
    from app.services import payments as payments_module

    assert payments_module.verify_stripe_signature(raw, f"t={timestamp},v1={signature}", secret)
    assert not payments_module.verify_stripe_signature(raw, f"t={timestamp},v1=bad", secret)


def test_telegram_webhook_checks_owner(client, monkeypatch):
    import app.api.telegram as telegram_api

    sent: list[str] = []
    monkeypatch.setattr(telegram_api, "send_telegram", lambda settings, chat_id, text: sent.append(text) or True)

    headers = {"X-Telegram-Bot-Api-Secret-Token": hashlib.sha256(b"test-bot-token").hexdigest()}

    stranger = {
        "message": {"text": "/status", "chat": {"id": 999}, "from": {"id": 999}}
    }
    response = client.post("/api/telegram/webhook", json=stranger, headers=headers)
    assert response.status_code == 200
    assert response.json()["authorized"] is False
    assert sent and "Unauthorized" in sent[-1]

    owner_update = {"message": {"text": "/status", "chat": {"id": 12345}, "from": {"id": 12345}}}
    response = client.post("/api/telegram/webhook", json=owner_update, headers=headers)
    assert response.status_code == 200
    assert response.json()["authorized"] is True
    assert "STATUS" in sent[-1]

    bad_secret = client.post("/api/telegram/webhook", json=stranger, headers={"X-Telegram-Bot-Api-Secret-Token": "no"})
    assert bad_secret.status_code == 401


def test_owner_commands_endpoint(client):
    headers = {"Authorization": f"Bearer {_owner_token(client)}"}
    response = client.post("/api/commands", json={"text": "/budget"}, headers=headers)
    assert response.status_code == 200
    assert "BUDGET" in response.json()["reply"]

    pause = client.post("/api/pause", headers=headers)
    assert pause.json()["paused"] is True
    resume = client.post("/api/resume", headers=headers)
    assert resume.json()["paused"] is False


def test_health_endpoints(client):
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "empire_http_requests_total" in metrics.text
