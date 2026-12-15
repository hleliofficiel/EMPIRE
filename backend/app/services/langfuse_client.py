"""Optional Langfuse LLM tracing. No-op when keys are missing."""
from __future__ import annotations

from ..config import Settings, get_settings


def enabled(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return bool(settings.langfuse_public_key and settings.langfuse_secret_key)


def trace(name: str, metadata: dict | None = None) -> None:
    return None
