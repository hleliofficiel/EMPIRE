"""Structured JSON logging for services, workers and the bot."""
from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone

# Keys that must never reach logs.
_SENSITIVE = {
    "password",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "stripe_secret_key",
    "telegram_bot_token",
    "openai_api_key",
    "anthropic_api_key",
    "gemini_api_key",
}


def scrub(value):
    if isinstance(value, dict):
        return {
            k: ("***" if k.lower() in _SENSITIVE or any(s in k.lower() for s in ("secret", "token", "api_key")) else scrub(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra = getattr(record, "extra_data", None)
        if extra:
            payload["data"] = scrub(extra)
        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
    logging.getLogger("httpx").setLevel("WARNING")


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
