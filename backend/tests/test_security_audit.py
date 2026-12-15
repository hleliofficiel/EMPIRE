"""Password hashing, tokens and the tamper-evident audit chain."""
from __future__ import annotations

from app.security import create_token, decode_token, hash_password, verify_password
from app.services import audit


def test_password_hash_roundtrip():
    stored = hash_password("correct horse battery")
    assert stored.startswith("pbkdf2_sha256$")
    assert verify_password("correct horse battery", stored)
    assert not verify_password("wrong password", stored)
    assert "correct horse battery" not in stored


def test_token_roundtrip_and_rejection():
    token = create_token("owner@example.com", "owner", ttl_minutes=5)
    payload = decode_token(token)
    assert payload is not None
    assert payload["sub"] == "owner@example.com"
    assert payload["role"] == "owner"

    header, body, signature = token.split(".")
    tampered = f"{header}.{body}.{'A' * len(signature)}"
    assert decode_token(tampered) is None
    assert decode_token("garbage") is None


def test_expired_token_is_rejected():
    token = create_token("owner@example.com", "owner", ttl_minutes=-1)
    assert decode_token(token) is None


def test_audit_chain_verifies_and_detects_tampering(db):
    audit.record(db, actor="ceo", action="test.one", entity="x", entity_id=1, data={"a": 1})
    audit.record(db, actor="finance", action="test.two", entity="x", entity_id=2, data={"b": 2})
    db.commit()

    ok, message = audit.verify_chain(db)
    assert ok, message
    assert "2 entries" in message

    from app.models import AuditLog

    row = db.query(AuditLog).order_by(AuditLog.id.asc()).first()
    row.data = row.data.replace('"a": 1', '"a": 999')
    db.commit()

    ok, message = audit.verify_chain(db)
    assert not ok
    assert "audit id" in message
