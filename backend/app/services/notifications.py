"""Outbound owner notifications.

Messages are stored first, then delivered by a sender callable. The default
sender posts to the Telegram Bot API. Tests inject their own sender.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..logging_setup import get_logger
from ..models import Notification

log = get_logger(__name__)

Sender = Callable[[str], tuple[bool, int | None]]


def enqueue(db: Session, text: str, channel: str = "telegram") -> Notification:
    notification = Notification(channel=channel, text=text, status="queued")
    db.add(notification)
    db.flush()
    return notification


def telegram_sender(settings: Settings | None = None) -> Sender:
    settings = settings or get_settings()

    def send(text: str) -> tuple[bool, int | None]:
        if not settings.telegram_bot_token or not settings.owner_telegram_id:
            return False, None
        url = f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage"
        try:
            response = httpx.post(
                url,
                json={
                    "chat_id": settings.owner_telegram_id,
                    "text": text[:4000],
                    "disable_web_page_preview": True,
                },
                timeout=20,
            )
            data = response.json()
            if response.status_code == 200 and data.get("ok"):
                return True, int(data["result"]["message_id"])
            log.warning("telegram send failed", extra={"extra_data": {"status": response.status_code}})
            return False, None
        except Exception as exc:  # network errors must not break the loop
            log.warning("telegram send error", extra={"extra_data": {"error": str(exc)}})
            return False, None

    return send


def deliver_pending(db: Session, sender: Sender | None = None, limit: int = 20) -> int:
    sender = sender or telegram_sender()
    pending = db.execute(
        select(Notification).where(Notification.status == "queued").order_by(Notification.id.asc()).limit(limit)
    ).scalars().all()
    sent = 0
    for item in pending:
        try:
            ok, message_id = sender(item.text)
        except Exception as exc:  # keep the queue alive
            log.warning("notification sender raised", extra={"extra_data": {"error": str(exc)}})
            ok, message_id = False, None
        if ok:
            item.status = "sent"
            item.telegram_message_id = message_id
            item.sent_at = datetime.now(timezone.utc)
            sent += 1
    db.flush()
    return sent


def notify(db: Session, text: str, sender: Sender | None = None) -> Notification:
    """Queue and try to deliver one message now."""
    notification = enqueue(db, text)
    if sender is not None:
        deliver_pending(db, sender, limit=1000)
    return notification
