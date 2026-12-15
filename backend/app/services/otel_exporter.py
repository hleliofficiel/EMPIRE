"""Optional OpenTelemetry export over OTLP/HTTP. No-op when endpoint is not configured."""
from __future__ import annotations

import json
import urllib.request
from typing import Any

from ..config import Settings, get_settings


def enabled(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return bool(getattr(settings, "otel_endpoint", ""))


def export_span(name: str, attributes: dict[str, Any] | None = None) -> bool:
    settings = get_settings()
    endpoint = getattr(settings, "otel_endpoint", "")
    if not endpoint:
        return False
    payload = {"resourceSpans": [{"scopeSpans": [{"spans": [{"name": name, "attributes": [{"key": k, "value": {"stringValue": str(v)}} for k, v in (attributes or {}).items()]}]}]}]}
    try:
        req = urllib.request.Request(endpoint, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5):
            return True
    except Exception:  # noqa: BLE001
        return False
