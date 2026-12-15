"""Telegram bot using long polling (python-telegram-bot)."""
from __future__ import annotations

import asyncio

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from ..config import Settings, get_settings
from ..db import get_session_factory, init_db
from ..logging_setup import configure_logging, get_logger
from ..services import commands

configure_logging()
log = get_logger("empire.telegram")


async def _dispatch(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    settings = get_settings()
    message = update.effective_message
    sender = update.effective_user
    if message is None or sender is None:
        return
    if settings.owner_telegram_id and sender.id != settings.owner_telegram_id:
        await message.reply_text("Unauthorized. This bot serves the system owner only.")
        return

    def work() -> str:
        db = get_session_factory(settings)()
        try:
            reply = commands.handle(db, message.text or "", settings=settings)
            db.commit()
            return reply
        finally:
            db.close()

    reply = await asyncio.to_thread(work)
    await message.reply_text(reply[:4000])


def build_application(settings: Settings | None = None) -> Application:
    settings = settings or get_settings()
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
    application = Application.builder().token(settings.telegram_bot_token).build()
    application.add_handler(CommandHandler(["start", "help", "language", "languages", "status", "agents", "projects", "opportunities",
                                            "revenue", "expenses", "profit", "budget", "customers", "sales",
                                            "tasks", "logs", "report", "pause", "resume", "shutdown",
                                            "withdrawals", "withdraw", "confirm_withdrawal", "services",
                                            "owner_requests", "owner_approve", "owner_reject", "policy_approve",
                                            "project_approve", "project_stop", "improvements", "ask",
                                            "selfdev", "browser", "browse", "accounts", "register",
                                            "tools", "discoveries", "capabilities", "perf", "sandbox", "skills"], _dispatch))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, _dispatch))
    return application


def run_polling(settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    init_db(settings)
    application = build_application(settings)
    log.info("telegram polling started")
    application.run_polling(drop_pending_updates=True, allowed_updates=["message"])
