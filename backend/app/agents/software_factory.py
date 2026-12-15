"""Software factory agent: builds and tests real code in the sandbox."""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from .base import BaseAgent
from ..services import sandbox, verification, tasks


class SoftwareFactoryAgent(BaseAgent):
    slug = "software_factory"
    name = "Software Factory"
    title = "Software Engineering Department"
    mission = "Build, test and deploy software in the sandbox."
    permissions = ["read", "browse", "write_code", "run_tests", "deploy"]
    skills = ["python", "fastapi", "nextjs", "testing"]
    tools = ["calculate", "web_fetch"]

    def handle(self, db: Session, task: TaskRecord) -> dict:
        payload = json.loads(task.payload or "{}")
        action = payload.get("action", "write_and_test")
        if action == "write_and_test":
            return self._write_and_test(db, task, payload)
        if action == "run_tests":
            return self._run_tests(db, task, payload)
        raise ValueError(f"unknown action {action}")

    def _write_and_test(self, db: Session, task: TaskRecord, payload: dict) -> dict:
        slug = payload.get("workspace", "sf-" + str(task.id))
        files = payload.get("files", {})
        test_cmd = payload.get("test_file")
        workdir = sandbox.workspace(slug, self.settings)
        for name, content in files.items():
            sandbox.write_text(workdir, name, content)
        result = {"workspace": str(workdir), "files": list(files.keys())}
        if test_cmd:
            run = sandbox.run_python(workdir, test_cmd, timeout_seconds=int(payload.get("timeout", 30)))
            result["test_run"] = run
            verification.add_evidence(db, task_id=task.id, kind="test", evidence={"run": run, "workspace": str(workdir)})
            if not run.get("ok"):
                raise RuntimeError(f"tests failed: {run.get('stderr', '')[:500]}")
        verification.add_evidence(db, task_id=task.id, kind="file", evidence={"files": list(files.keys()), "workspace": str(workdir)})
        return result

    def _run_tests(self, db: Session, task: TaskRecord, payload: dict) -> dict:
        slug = payload.get("workspace", "")
        if not slug:
            raise ValueError("workspace required")
        workdir = Path(payload.get("workdir", "")) if payload.get("workdir") else sandbox.workspace(slug, self.settings)
        run = sandbox.run_python(workdir, payload["test_file"], timeout_seconds=int(payload.get("timeout", 30)))
        verification.add_evidence(db, task_id=task.id, kind="test", evidence={"run": run})
        if not run.get("ok"):
            raise RuntimeError(run.get("stderr", "tests failed")[:500])
        return {"run": run}
