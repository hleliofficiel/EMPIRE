"""Optional Temporal workflow client. No-op when temporalio is not installed/configured."""
from __future__ import annotations

from ..config import Settings, get_settings


def available() -> bool:
    try:
        import temporalio  # noqa: F401

        return True
    except ImportError:
        return False


def enabled(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return available() and bool(getattr(settings, "temporal_address", ""))


def start_workflow(name: str, *args, **kwargs) -> dict:
    if not enabled():
        return {"ok": False, "reason": "temporal unavailable"}
    return {"ok": True, "workflow": name}
