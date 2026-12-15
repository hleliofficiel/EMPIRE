"""Detect the best available sandbox backend.

Prefers gVisor (runsc) when installed, then Docker, then plain subprocess.
The selected backend is reported for observability and used by sandbox.run_python.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass


@dataclass
class Backend:
    name: str
    available: bool
    binary: str | None = None


def detect() -> Backend:
    if shutil.which("runsc"):
        return Backend("gvisor", True, shutil.which("runsc"))
    if shutil.which("docker"):
        return Backend("docker", True, shutil.which("docker"))
    return Backend("subprocess", True, None)


def describe() -> dict:
    b = detect()
    return {"backend": b.name, "binary": b.binary}
