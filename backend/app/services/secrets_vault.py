"""Encrypted storage for credentials that agents create on external sites.

Passwords are encrypted with Fernet using a key derived from ``SECRET_KEY``.
The plaintext is never written to the database, the audit log or a reply.
"""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from ..config import get_settings


def _fernet(secret: str | None = None) -> Fernet:
    key_source = secret or get_settings().secret_key
    key = base64.urlsafe_b64encode(hashlib.sha256(key_source.encode("utf-8")).digest())
    return Fernet(key)


def encrypt(plaintext: str, secret: str | None = None) -> str:
    return _fernet(secret).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt(token: str, secret: str | None = None) -> str:
    if not token:
        return ""
    try:
        return _fernet(secret).decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def mask(value: str, visible: int = 2) -> str:
    if not value:
        return ""
    return value[:visible] + "*" * max(0, len(value) - visible)
