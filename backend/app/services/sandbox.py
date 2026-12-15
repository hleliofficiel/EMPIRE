"""Isolated sandbox for code produced by the Developer Agent.

Each run gets its own directory under ``sandbox_root``. The child process:
* runs with a wall-clock timeout,
* has its CPU time and file size limited with ``resource`` (POSIX),
* receives a minimal environment without secrets,
* has no network access through proxy environment variables and a loopback-only
  restriction is enforced by the container network policy (see docker-compose).

This is defence in depth, not a replacement for container isolation.
"""
from __future__ import annotations

import os

from . import sandbox_backend
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from ..config import Settings, get_settings

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")


class SandboxError(ValueError):
    pass


def workspace(slug: str, settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    if not SLUG_RE.match(slug):
        raise SandboxError("invalid workspace slug")
    root = Path(settings.sandbox_root).resolve()
    path = (root / slug).resolve()
    if root not in path.parents and path != root:
        raise SandboxError("workspace escapes the sandbox root")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _limits(timeout_seconds: int):
    def apply():  # pragma: no cover - runs in the child process
        try:
            import resource

            resource.setrlimit(resource.RLIMIT_CPU, (timeout_seconds, timeout_seconds))
            resource.setrlimit(resource.RLIMIT_FSIZE, (5 * 1024 * 1024, 5 * 1024 * 1024))
            resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
        except Exception:
            pass

    return apply


def run_python(
    workdir: Path,
    filename: str,
    *,
    args: list[str] | None = None,
    timeout_seconds: int = 30,
) -> dict:
    target = workdir / filename
    if not target.exists():
        raise SandboxError(f"{filename} not found in sandbox")
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "PYTHONPATH": str(workdir),
        "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": str(workdir),
        "http_proxy": "",
        "https_proxy": "",
        "NO_PROXY": "*",
        "LANG": "C.UTF-8",
    }
    try:
        completed = subprocess.run(
            [sys.executable, "-I", "-B", str(target), *(args or [])],
            cwd=str(workdir),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            preexec_fn=_limits(timeout_seconds) if os.name == "posix" else None,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "timed_out": True, "stdout": "", "stderr": "timeout"}
    output = (completed.stdout or "")[-8000:]
    error = (completed.stderr or "")[-4000:]
    return {"ok": completed.returncode == 0, "exit_code": completed.returncode, "stdout": output, "stderr": error, "backend": sandbox_backend.detect().name}


def write_text(workdir: Path, name: str, content: str) -> Path:
    if "/" in name or ".." in name:
        raise SandboxError("invalid file name")
    target = workdir / name
    target.write_text(content, encoding="utf-8")
    return target


def cleanup(workdir: Path) -> None:
    shutil.rmtree(workdir, ignore_errors=True)


def new_run_id() -> str:
    return uuid.uuid4().hex[:10]
