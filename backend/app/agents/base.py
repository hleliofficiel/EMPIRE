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
        """Dispatch shared capability tasks, then the agent's own work.

        Wrapped with tracing, awareness (memory context) and reflection so
        every agent learns from every task.
        """
        from ..services import tracing, tool_registry, memory_cortex, reflection

        settings = self.settings
        trace_id = tracing.new_trace_id()
        span = tracing.start_span(
            db,
            trace_id=trace_id,
            name=f"task:{task.kind}:{task.title[:60]}",
            kind="task",
            agent_slug=self.slug,
            task_id=task.id,
            data={"priority": task.priority},
        )
        # awareness: load relevant memory into working memory
        try:
            ctx = memory_cortex.build_context(db, agent_slug=self.slug, task_title=task.title, task_description=task.description)
            if ctx.get("facts") or ctx.get("episodes"):
                memory.remember(db, self.slug, "_last_context", ctx, scope="short_term", importance=1)
        except Exception:  # noqa: BLE001
            pass
        try:
            if task.kind == "self_develop":
                result = self.self_develop(db) or {}
            elif task.kind == "browse_site":
                result = self.browse_site(db, task) or {}
            elif task.kind == "register_account":
                result = self.register_account(db, task) or {}
            elif task.kind == "workflow_step":
                from ..services import workflows

                result = workflows.execute_step(db, task) or {}
            else:
                result = self.handle(db, task) or {}
            # reflection on success
            try:
                refl = reflection.reflect(db, agent_slug=self.slug, task=task, result=result, settings=settings)
                result = dict(result)
                result["_reflection"] = refl
            except Exception:  # noqa: BLE001
                pass
            tracing.finish_span(db, span, status="ok", data={"result_keys": list(result.keys())[:10]})
            return result
        except Exception as exc:  # noqa: BLE001
            try:
                reflection.reflect(db, agent_slug=self.slug, task=task, result=None, error=str(exc), settings=settings)
            except Exception:  # noqa: BLE001
                pass
            tracing.finish_span(db, span, status="error", data={"error": str(exc)[:300]})
            raise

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

    # -- cognition --------------------------------------------------------- #
    def recall_context(self, db: Session, query: str = "", limit: int = 6) -> str:
        from ..services import memory_cortex

        ctx = memory_cortex.build_context(
            db, agent_slug=self.slug, task_title=query or self.mission, task_description="", limit=limit
        )
        return memory_cortex.context_text(ctx)

    def use_tool(self, db: Session, name: str, args: dict | None = None, task_id: int | None = None) -> dict:
        from ..services import tool_registry

        tool_registry.ensure_seeded(db, self.settings)
        return tool_registry.call_tool(
            db, name=name, args=args or {}, agent_slug=self.slug, settings=self.settings, task_id=task_id
        )

    def record_experience(
        self, db: Session, *, title: str, content: str, outcome: str = "success", importance: int = 1, tags: str = ""
    ) -> None:
        from ..services import memory_cortex

        memory_cortex.record_episode(
            db, agent_slug=self.slug, title=title, content=content, outcome=outcome, importance=importance, tags=tags
        )

    def learn(self, db: Session, *, subject: str, predicate: str, obj: str, confidence: float = 1.0, importance: int = 1) -> None:
        from ..services import memory_cortex

        memory_cortex.learn_fact(
            db, agent_slug=self.slug, subject=subject, predicate=predicate, obj=obj, confidence=confidence, importance=importance
        )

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
        from ..services import model_intelligence

        result = self.ai.complete(
            db,
            agent_slug=self.slug,
            task_kind=task_kind,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            force_json=force_json,
            max_tokens=max_tokens,
            preferred_models=model_intelligence.preferred_models(task_kind),
        )
        return result.text, result.ok
