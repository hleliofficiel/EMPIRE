"""Worker: APScheduler loops, notification delivery and optional Telegram polling.

Run as a separate container: ``python -m app.worker``.
"""
from __future__ import annotations

import time

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from .config import get_settings
from .db import get_session_factory, init_db
from .logging_setup import configure_logging, get_logger
from .services import finance, lifecycle, notifications
from .services.orchestrator import Orchestrator

configure_logging()
log = get_logger("empire.worker")
settings = get_settings()


def _paused(db) -> bool:
    return finance.get_setting(db, "autonomous_paused") == "1"


def with_db(fn):
    def wrapper(*args, **kwargs):
        db = get_session_factory(settings)()
        try:
            return fn(db, *args, **kwargs)
        except Exception as exc:
            log.warning("job failed", extra={"extra_data": {"job": fn.__name__, "error": str(exc)}})
            db.rollback()
        finally:
            db.close()

    return wrapper


@with_db
def job_queue(db):
    if _paused(db):
        return
    Orchestrator(settings).process_queue(db, limit=settings.max_tasks_per_cycle)


@with_db
def job_notifications(db):
    notifications.deliver_pending(db, notifications.telegram_sender(settings))
    db.commit()


@with_db
def job_recovery(db):
    if _paused(db):
        return
    lifecycle.run_recovery(db, settings)
    db.commit()


@with_db
def job_daily(db):
    if _paused(db):
        return
    lifecycle.run_daily(db, settings)


@with_db
def job_weekly(db):
    if _paused(db):
        return
    lifecycle.run_weekly(db, settings)


@with_db
def job_monthly(db):
    if _paused(db):
        return
    lifecycle.run_monthly(db, settings)


def build_scheduler() -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(job_queue, IntervalTrigger(seconds=60), id="queue", max_instances=1, coalesce=True)
    scheduler.add_job(job_notifications, IntervalTrigger(seconds=30), id="notifications", max_instances=1)
    scheduler.add_job(job_recovery, IntervalTrigger(minutes=10), id="recovery", max_instances=1)
    scheduler.add_job(
        job_daily,
        CronTrigger(hour=settings.daily_loop_hour_utc, minute=0),
        id="daily",
        max_instances=1,
    )
    scheduler.add_job(
        job_weekly,
        CronTrigger(day_of_week=settings.weekly_loop_weekday_utc, hour=settings.daily_loop_hour_utc, minute=15),
        id="weekly",
        max_instances=1,
    )
    scheduler.add_job(
        job_monthly,
        CronTrigger(day=settings.monthly_loop_day_utc, hour=settings.daily_loop_hour_utc, minute=30),
        id="monthly",
        max_instances=1,
    )
    return scheduler


def main() -> None:
    init_db(settings)
    scheduler = build_scheduler()
    scheduler.start()
    log.info("worker started with %d jobs", len(scheduler.get_jobs()))

    if settings.telegram_bot_token and settings.telegram_polling:
        from .bots.telegram_bot import run_polling

        run_polling(settings)  # blocks
        return

    try:
        while True:
            time.sleep(30)
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown()
        log.info("worker stopped")


if __name__ == "__main__":
    main()
