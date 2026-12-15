"""Agent base class and shared behaviour."""
from __future__ import annotations

import json
from dataclasses import dataclass

from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import AgentRecord, TaskRecord
from ..services import memory, notifications, tasks
from ..services.ai_providers import ProviderManager, get_manager
from ..services.notifications import Sender
from ..services.research import SearchProvider


class PermissionDenied(PermissionError):
    pass


@dataclass
class AgentContext:
    db: Session
    settings: Settings
    ai: ProviderManager
    search: SearchProvider | None
    sender: Sender | None


class BaseAgent:
    slug: str = "base"
    name: str = "Base Agent"
    title: str = ""
    mission: str = ""
    permissions: list[str] = []
    skills: list[str] = []
    tools: list[str] = []

    def __init__(
        self,
        settings: Settings | None = None,
        search_provider: SearchProvider | None = None,
        ai_manager: ProviderManager | None = None,
        sender: Sender | None = None,
    ):
        self.settings = settings or get_settings()
        self.search_provider = search_provider
        self.ai = ai_manager or get_manager(self.settings)
        self.sender = sender

    # -- permissions ------------------------------------------------------- #
    def require(self, permission: str, db: Session | None = None) -> None:
        if "admin" in self.permissions or permission in self.permissions:
            return
        raise PermissionDenied(f"{self.slug} lacks permission '{permission}'")

    def can(self, permission: str) -> bool:
        return "admin" in self.permissions or permission in self.permissions

    def ensure_registered(self, db: Session) -> AgentRecord:
        return tasks.ensure_agent(
            db,
            slug=self.slug,
            name=self.name,
            title=self.title,
            mission=self.mission,
            permissions=self.permissions,
        )

    # -- work -------------------------------------------------------------- #
    def handle(self, db: Session, task: TaskRecord) -> dict:  # pragma: no cover - abstract
        raise NotImplementedError

    def execute(self, db: Session, task: TaskRecord) -> dict:
        """Dispatch shared capability tasks, then the agent's own work."""
        if task.kind == "self_develop":
            return self.self_develop(db)
        if task.kind == "browse_site":
            return self.browse_site(db, task)
        if task.kind == "register_account":
            return self.register_account(db, task)
        return self.handle(db, task)

    def self_develop(self, db: Session) -> dict:
        """Review own work, write lessons and propose safe improvements."""
        from ..services import self_development

        return self_development.review(db, self, self.settings)

    def browse_site(self, db: Session, task: TaskRecord) -> dict:
        """Read a public web page with this agent's private browser profile."""
        self.require("browse")
        payload = json.loads(task.payload or "{}")
        url = str(payload.get("url", "")).strip()
        if not url:
            raise ValueError("browse_site needs a url")
        from ..services.browser import AgentBrowser

        result = AgentBrowser(self.slug, self.settings).visit(
            db,
            url,
            purpose=str(payload.get("purpose", "read")),
            screenshot=bool(payload.get("screenshot", False)),
        )
        if not result.get("ok"):
            if result.get("blocked"):
                return {"blocked": True, "reason": result.get("error", "browser blocked the URL")}
            raise RuntimeError(result.get("error", "browser read failed"))
        memory.add_knowledge(
            db,
            title=f"Browser: {result.get('title') or url}"[:300],
            content=(result.get("text") or "")[:4000],
            source_url=url,
            tags=f"browser,{self.slug}",
            author=self.slug,
        )
        self.remember(
            db,
            "browser:last",
            {"url": url, "title": result.get("title", ""), "engine": result.get("engine", "")},
            scope="short_term",
        )
        return {
            "url": url,
            "title": result.get("title", ""),
            "chars": len(result.get("text") or ""),
            "engine": result.get("engine", ""),
            "screenshot": result.get("screenshot", ""),
        }

    def register_account(self, db: Session, task: TaskRecord) -> dict:
        """Register an account on a website after owner approval."""
        self.require("register_account")
        payload = json.loads(task.payload or "{}")
        url = str(payload.get("url", "")).strip()
        if not url:
            raise ValueError("register_account needs a url")
        from ..services.browser import AgentBrowser

        result = AgentBrowser(self.slug, self.settings).register(
            db,
            url=url,
            purpose=str(payload.get("purpose", "")),
            sender=self.sender,
            task=task,
        )
        if result.get("blocked"):
            return result
        if not result.get("ok"):
            raise RuntimeError(result.get("error", "registration failed"))
        return result

    # -- helpers ----------------------------------------------------------- #
    def notify(self, db: Session, text: str) -> None:
        notifications.notify(db, text, self.sender)

    def remember(self, db: Session, key: str, value, scope: str = "long_term", importance: int = 1):
        return memory.remember(db, self.slug, key, value, scope=scope, importance=importance)

    def recall(self, db: Session, key: str, scope: str = "long_term", default=None):
        return memory.recall(db, self.slug, key, scope=scope, default=default)

    def ask_ai(
        self,
        db: Session,
        *,
        system: str,
        user: str,
        task_kind: str,
        force_json: bool = False,
        max_tokens: int = 700,
    ) -> tuple[str, bool]:
        result = self.ai.complete(
            db,
            agent_slug=self.slug,
            task_kind=task_kind,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            force_json=force_json,
            max_tokens=max_tokens,
        )
        return result.text, result.ok
