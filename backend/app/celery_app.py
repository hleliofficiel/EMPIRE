"""Celery app for Redis-backed task execution (optional alternative to APScheduler).

Start the API with ``celery -A app.celery_app worker`` and
``celery -A app.celery_app beat`` inside the worker container.
"""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from .config import get_settings

settings = get_settings()

celery_app = Celery("empire", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.timezone = "UTC"
celery_app.conf.beat_schedule = {
    "process-queue": {"task": "empire.process_queue", "schedule": 60.0},
    "deliver-notifications": {"task": "empire.deliver_notifications", "schedule": 30.0},
    "recovery": {"task": "empire.recovery", "schedule": 600.0},
    "daily-loop": {"task": "empire.daily", "schedule": crontab(hour=settings.daily_loop_hour_utc, minute=0)},
    "weekly-loop": {
        "task": "empire.weekly",
        "schedule": crontab(day_of_week=settings.weekly_loop_weekday_utc, hour=settings.daily_loop_hour_utc, minute=15),
    },
    "monthly-loop": {
        "task": "empire.monthly",
        "schedule": crontab(day_of_month=settings.monthly_loop_day_utc, hour=settings.daily_loop_hour_utc, minute=30),
    },
}


def _session():
    from .db import get_session_factory, init_db

    init_db(settings)
    return get_session_factory(settings)()


def _paused(db) -> bool:
    from .services import finance

    return finance.get_setting(db, "autonomous_paused") == "1"


@celery_app.task(name="empire.process_queue")
def process_queue() -> int:
    from .services.orchestrator import Orchestrator

    db = _session()
    try:
        if _paused(db):
            return 0
        results = Orchestrator(settings).process_queue(db)
        db.commit()
        return len(results)
    finally:
        db.close()


@celery_app.task(name="empire.deliver_notifications")
def deliver_notifications() -> int:
    from .services import notifications

    db = _session()
    try:
        count = notifications.deliver_pending(db, notifications.telegram_sender(settings))
        db.commit()
        return count
    finally:
        db.close()


@celery_app.task(name="empire.recovery")
def recovery() -> dict:
    from .services import lifecycle

    db = _session()
    try:
        result = lifecycle.run_recovery(db, settings)
        db.commit()
        return result
    finally:
        db.close()


@celery_app.task(name="empire.daily")
def daily() -> dict:
    from .services import lifecycle

    db = _session()
    try:
        if _paused(db):
            return {"status": "paused"}
        return lifecycle.run_daily(db, settings)
    finally:
        db.close()


@celery_app.task(name="empire.weekly")
def weekly() -> dict:
    from .services import lifecycle

    db = _session()
    try:
        if _paused(db):
            return {"status": "paused"}
        return lifecycle.run_weekly(db, settings)
    finally:
        db.close()


@celery_app.task(name="empire.monthly")
def monthly() -> dict:
    from .services import lifecycle

    db = _session()
    try:
        if _paused(db):
            return {"status": "paused"}
        return lifecycle.run_monthly(db, settings)
    finally:
        db.close()
