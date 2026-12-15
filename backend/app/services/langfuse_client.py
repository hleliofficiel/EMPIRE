"""Optional Langfuse LLM tracing over REST. No-op when keys are missing."""
from __future__ import annotations

import base64
import json
import urllib.request

from ..config import Settings, get_settings


def enabled(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return bool(settings.langfuse_public_key and settings.langfuse_secret_key)


def trace(name: str, metadata: dict | None = None) -> bool:
    settings = get_settings()
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return False
    host = settings.langfuse_host or "https://cloud.langfuse.com"
    creds = base64.b64encode(f"{settings.langfuse_public_key}:{settings.langfuse_secret_key}".encode()).decode()
    payload = {"name": name, "metadata": metadata or {}}
    try:
        req = urllib.request.Request(f"{host}/api/public/traces", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", "Authorization": f"Basic {creds}"}, method="POST")
        with urllib.request.urlopen(req, timeout=5):
            return True
    except Exception:  # noqa: BLE001
        return False
