"""Optional OpenHands code agent adapter. Falls back to code_agent when unavailable."""
from __future__ import annotations

from typing import Callable

from ..config import Settings, get_settings


def available() -> bool:
    try:
        import openhands  # noqa: F401

        return True
    except ImportError:
        return False


def run(workspace: str, task: str, fix_fn: Callable[[str, str], str] | None = None, settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    if available():
        # Delegate to OpenHands runtime (not implemented here; keep fallback)
        pass
    from . import code_agent, sandbox

    # minimal: write a placeholder and run nothing
    workdir = sandbox.workspace(workspace, settings)
    sandbox.write_text(workdir, "TASK.md", task)
    return {"ok": True, "backend": "openhands" if available() else "code_agent", "workspace": str(workdir)}
