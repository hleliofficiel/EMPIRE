"""Telegram webhook. Owner identity is checked by Telegram user id."""
from __future__ import annotations

import hashlib
import hmac

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request

from ..config import Settings, get_settings
from ..db import get_session_factory
from ..services import commands

router = APIRouter(prefix="/api/telegram", tags=["telegram"])


def expected_secret(settings: Settings) -> str:
    if settings.telegram_webhook_secret:
        return settings.telegram_webhook_secret
    return hashlib.sha256(settings.telegram_bot_token.encode()).hexdigest()


def send_telegram(settings: Settings, chat_id: int | str, text: str) -> bool:
    if not settings.telegram_bot_token:
        return False
    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True},
            timeout=20,
        )
        return response.status_code == 200
    except Exception:
        return False


@router.post("/webhook")
async def webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str = Header(default=""),
    settings: Settings = Depends(get_settings),
):
    if not settings.telegram_bot_token:
        raise HTTPException(status_code=503, detail="telegram bot token is not configured")
    if not hmac.compare_digest(x_telegram_bot_api_secret_token, expected_secret(settings)):
        raise HTTPException(status_code=401, detail="invalid webhook secret")

    update = await request.json()
    message = update.get("message") or update.get("edited_message") or {}
    chat = message.get("chat", {})
    sender = message.get("from", {})
    text = message.get("text", "")
    chat_id = chat.get("id")
    if not text or chat_id is None:
        return {"ok": True}

    if int(sender.get("id", 0)) != int(settings.owner_telegram_id or -1):
        send_telegram(settings, chat_id, "Unauthorized. This bot serves the system owner only.")
        return {"ok": True, "authorized": False}

    factory = get_session_factory(settings)
    db = factory()
    try:
        reply = commands.handle(db, text, settings=settings)
        db.commit()
    finally:
        db.close()
    send_telegram(settings, chat_id, reply)
    return {"ok": True, "authorized": True}
