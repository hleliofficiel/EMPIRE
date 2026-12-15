"""Agent base class and shared behaviour."""
from __future__ import annotations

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
