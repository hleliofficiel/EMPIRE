"""Tool registry: agents discover and call tools dynamically.

Built-in tools ship with the system. Additional open-source tools can be
dropped into ``data/tools/*.py``; each module must expose ``register(registry)``.
"""
from __future__ import annotations

import importlib.util
import json
import time
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import ToolDefinition, ToolInvocation


class ToolError(Exception):
    pass


BUILTIN_HANDLERS: dict[str, Callable[[dict, "ToolContext"], Any]] = {}


class ToolContext:
    def __init__(self, db: Session, agent_slug: str, settings: Settings, task_id: int | None = None):
        self.db = db
        self.agent_slug = agent_slug
        self.settings = settings
        self.task_id = task_id


def _builtin_web_fetch(args: dict, ctx: ToolContext) -> dict:
    url = str(args.get("url", "")).strip()
    if not url:
        raise ToolError("url required")
    from .browser import AgentBrowser

    res = AgentBrowser(ctx.agent_slug, ctx.settings).visit(ctx.db, url, purpose=str(args.get("purpose", "read")), screenshot=False)
    return {"ok": bool(res.get("ok")), "title": res.get("title", ""), "text": (res.get("text") or "")[:4000], "error": res.get("error", "")}


def _builtin_calculate(args: dict, ctx: ToolContext) -> dict:
    expr = str(args.get("expression", "")).strip()
    if not expr:
        raise ToolError("expression required")
    # safe eval: only digits/operators/parens/space
    allowed = set("0123456789+-*/()., eE")
    if any(c not in allowed for c in expr):
        raise ToolError("disallowed characters in expression")
    try:
        value = eval(expr, {"__builtins__": {}}, {})  # noqa: S307 - guarded above
    except Exception as exc:  # noqa: BLE001
        raise ToolError(f"eval failed: {exc}") from exc
    return {"result": value}


def _builtin_search_memory(args: dict, ctx: ToolContext) -> dict:
    from . import memory, memory_cortex

    q = str(args.get("query", ""))
    facts = memory_cortex.recall_facts(ctx.db, agent_slug=ctx.agent_slug, query=q, limit=int(args.get("limit", 8)))
    eps = memory_cortex.recall_episodes(ctx.db, agent_slug=ctx.agent_slug, query=q, limit=int(args.get("limit", 8)))
    return {
        "facts": [{"subject": f.subject, "predicate": f.predicate, "object": f.object} for f in facts],
        "episodes": [{"title": e.title, "outcome": e.outcome} for e in eps],
    }


def _builtin_kg_search(args: dict, ctx: ToolContext) -> dict:
    from . import knowledge_graph as kg

    ents = kg.find_entities(ctx.db, query=str(args.get("query", "")), limit=int(args.get("limit", 10)))
    return {"entities": [{"id": e.id, "kind": e.kind, "name": e.name} for e in ents]}


BUILTIN_HANDLERS["web_fetch"] = _builtin_web_fetch
BUILTIN_HANDLERS["calculate"] = _builtin_calculate
BUILTIN_HANDLERS["search_memory"] = _builtin_search_memory
BUILTIN_HANDLERS["knowledge_graph_search"] = _builtin_kg_search


BUILTIN_DEFS = [
    ("web_fetch", "Read a public web page and return its text.", {"type": "object", "properties": {"url": {"type": "string"}, "purpose": {"type": "string"}}, "required": ["url"]}, "web_fetch", True, True),
    ("calculate", "Evaluate a safe arithmetic expression.", {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]}, "calculate", True, True),
    ("search_memory", "Search the agent's layered memory.", {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]}, "search_memory", True, True),
    ("knowledge_graph_search", "Search the knowledge graph entities.", {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]}, "knowledge_graph_search", True, True),
]


def ensure_seeded(db: Session, settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    seed_builtins(db)
    load_plugins(settings, db)


def seed_builtins(db: Session) -> None:
    for name, desc, schema, handler, builtin, opensrc in BUILTIN_DEFS:
        existing = db.execute(select(ToolDefinition).where(ToolDefinition.name == name)).scalar_one_or_none()
        if existing is None:
            db.add(ToolDefinition(name=name, description=desc, schema=json.dumps(schema), handler=handler, is_builtin=True, enabled=True, open_source=opensrc))
    db.flush()


def load_plugins(settings: Settings, db: Session) -> int:
    """Load open-source tool plugins from data/tools/*.py."""
    root = Path(settings.data_path) / "tools"
    root.mkdir(parents=True, exist_ok=True)
    count = 0
    for path in sorted(root.glob("*.py")):
        try:
            spec = importlib.util.spec_from_file_location(f"tool_plugin_{path.stem}", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)  # type: ignore[union-attr]
            if hasattr(mod, "register"):
                mod.register(_PluginRegistrar(db))
                count += 1
        except Exception:  # noqa: BLE001
            continue
    db.flush()
    return count


class _PluginRegistrar:
    def __init__(self, db: Session):
        self.db = db

    def add(self, name: str, description: str, schema: dict, handler: Callable[[dict, ToolContext], Any], *, permission: str = "", open_source: bool = True) -> None:
        # store handler in a module-level registry for plugins
        PLUGIN_HANDLERS[name] = handler
        existing = self.db.execute(select(ToolDefinition).where(ToolDefinition.name == name)).scalar_one_or_none()
        if existing is None:
            self.db.add(ToolDefinition(name=name, description=description, schema=json.dumps(schema), handler=f"plugin:{name}", permission=permission, is_builtin=False, enabled=True, open_source=open_source))


PLUGIN_HANDLERS: dict[str, Callable[[dict, ToolContext], Any]] = {}


def _resolve_handler(name: str) -> Callable[[dict, ToolContext], Any] | None:
    if name in BUILTIN_HANDLERS:
        return BUILTIN_HANDLERS[name]
    if name in PLUGIN_HANDLERS:
        return PLUGIN_HANDLERS[name]
    return None


def list_tools(db: Session, *, agent_slug: str | None = None, enabled_only: bool = True) -> list[ToolDefinition]:
    stmt = select(ToolDefinition)
    if enabled_only:
        stmt = stmt.where(ToolDefinition.enabled.is_(True))
    rows = list(db.execute(stmt).scalars())
    if agent_slug:
        # filter by permission later in caller; here return all enabled
        pass
    return rows


def call_tool(
    db: Session,
    *,
    name: str,
    args: dict,
    agent_slug: str,
    settings: Settings | None = None,
    task_id: int | None = None,
) -> dict:
    settings = settings or get_settings()
    tool = db.execute(select(ToolDefinition).where(ToolDefinition.name == name)).scalar_one_or_none()
    if tool is None or not tool.enabled:
        raise ToolError(f"unknown or disabled tool: {name}")
    handler = _resolve_handler(name)
    # plugin handlers keyed by name stored as plugin:name
    if handler is None and tool.handler.startswith("plugin:"):
        handler = PLUGIN_HANDLERS.get(tool.handler.split(":", 1)[1])
    if handler is None:
        raise ToolError(f"no handler for tool: {name}")
    ctx = ToolContext(db=db, agent_slug=agent_slug, settings=settings, task_id=task_id)
    t0 = time.time()
    invocation = ToolInvocation(tool_name=name, agent_slug=agent_slug, task_id=task_id, input=json.dumps(args, ensure_ascii=False, default=str))
    db.add(invocation)
    db.flush()
    try:
        result = handler(args or {}, ctx)
        invocation.ok = True
        invocation.output = json.dumps(result, ensure_ascii=False, default=str)[:8000]
    except Exception as exc:  # noqa: BLE001
        invocation.ok = False
        invocation.error = str(exc)[:2000]
        invocation.output = "{}"
        db.flush()
        raise
    finally:
        invocation.latency_ms = int((time.time() - t0) * 1000)
        db.flush()
    return result if isinstance(result, dict) else {"result": result}
