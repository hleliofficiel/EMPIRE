"""Optional OpenTelemetry export. No-op when OTEL endpoint is not configured."""
from __future__ import annotations

from ..config import Settings, get_settings


def enabled(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return bool(getattr(settings, "otel_endpoint", "") if hasattr(settings, "otel_endpoint") else False)


def export_span(name: str, attributes: dict | None = None) -> None:
    # no-op placeholder: real exporter wired when opentelemetry-sdk installed
    return None
