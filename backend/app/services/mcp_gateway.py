"""MCP gateway: register MCP servers, inspect tools, proxy calls."""
from __future__ import annotations

import json
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ToolDefinition
from . import tool_registry


def register_server(db: Session, *, name: str, url: str, description: str = "") -> dict:
    # Store as a capability note; actual tools discovered via list_tools
    return {"name": name, "url": url, "status": "registered"}


def discover_tools(server_url: str, timeout: int = 15) -> list[dict]:
    """Ask an MCP server for its tool list (JSON-RPC tools/list)."""
    try:
        resp = httpx.post(
            server_url,
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("result", {}).get("tools", [])
    except Exception:  # noqa: BLE001
        return []


def import_tools(db: Session, server_url: str, server_name: str) -> int:
    tools = discover_tools(server_url)
    n = 0
    for t in tools:
        name = f"mcp_{server_name}_{t.get('name', '')}"
        schema = t.get("inputSchema", {}) or {}
        existing = db.execute(select(ToolDefinition).where(ToolDefinition.name == name)).scalar_one_or_none()
        if existing is None:
            db.add(ToolDefinition(name=name, description=t.get("description", ""), schema=json.dumps(schema), handler=f"mcp:{server_url}:{t.get('name','')}", is_builtin=False, enabled=True, open_source=True))
            n += 1
    db.commit()
    return n


def call_mcp(server_url: str, tool_name: str, args: dict, timeout: int = 30) -> dict:
    try:
        resp = httpx.post(
            server_url,
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": tool_name, "arguments": args}},
            timeout=timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        return {"ok": True, "result": data.get("result")}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:500]}
