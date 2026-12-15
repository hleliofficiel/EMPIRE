"""Self-correcting code agent.

Writes code to the sandbox, runs tests, and on failure calls a fix function
(which may use an AI model) to repair the code, then retries. Bounded.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from ..config import Settings, get_settings
from . import sandbox


def run_loop(
    *,
    settings: Settings | None = None,
    workspace: str,
    files: dict[str, str],
    test_file: str,
    fix_fn: Callable[[str, str], str] | None = None,
    target_file: str | None = None,
    max_iters: int = 3,
    timeout: int = 30,
) -> dict:
    settings = settings or get_settings()
    workdir = sandbox.workspace(workspace, settings)
    for name, content in files.items():
        sandbox.write_text(workdir, name, content)

    target = target_file or (list(files.keys())[0] if files else None)
    history: list[dict] = []
    for it in range(1, max_iters + 1):
        run = sandbox.run_python(workdir, test_file, timeout_seconds=timeout)
        history.append({"iter": it, "ok": bool(run.get("ok")), "stderr": (run.get("stderr") or "")[:300]})
        if run.get("ok"):
            return {"ok": True, "iterations": it, "history": history, "workspace": str(workdir)}
        if fix_fn is None or it == max_iters or target is None:
            break
        try:
            code = (workdir / target).read_text()
        except FileNotFoundError:
            break
        err = (run.get("stderr") or run.get("stdout") or "")[:1500]
        try:
            fixed = fix_fn(code, err)
        except Exception:  # noqa: BLE001
            break
        if not fixed or fixed == code:
            break
        sandbox.write_text(workdir, target, fixed)

    final = sandbox.run_python(workdir, test_file, timeout_seconds=timeout)
    history.append({"iter": len(history) + 1, "ok": bool(final.get("ok")), "stderr": (final.get("stderr") or "")[:300]})
    return {"ok": bool(final.get("ok")), "iterations": len(history), "history": history, "workspace": str(workdir)}
