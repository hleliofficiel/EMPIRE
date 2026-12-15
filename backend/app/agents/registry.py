"""Agent registry: definitions and lookup."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..models import AgentRecord
from .base import BaseAgent
from .implementations import (
    BusinessStrategyAgent,
    CEOAgent,
    CustomerSupportAgent,
    DeveloperAgent,
    FinanceAgent,
    MarketingAgent,
    MarketResearchAgent,
    ProductAgent,
    RiskComplianceAgent,
    SalesAgent,
)
from .software_factory import SoftwareFactoryAgent

AGENT_CLASSES: list[type[BaseAgent]] = [
    SoftwareFactoryAgent,
    CEOAgent,
    MarketResearchAgent,
    BusinessStrategyAgent,
    DeveloperAgent,
    ProductAgent,
    MarketingAgent,
    SalesAgent,
    CustomerSupportAgent,
    FinanceAgent,
    RiskComplianceAgent,
]

AGENTS_BY_SLUG = {cls.slug: cls for cls in AGENT_CLASSES}


def build_agent(slug: str, settings: Settings | None = None, **kwargs) -> BaseAgent:
    cls = AGENTS_BY_SLUG.get(slug)
    if cls is None:
        raise KeyError(f"unknown agent {slug}")
    return cls(settings=settings, **kwargs)


def all_agents(settings: Settings | None = None, **kwargs) -> list[BaseAgent]:
    settings = settings or get_settings()
    return [cls(settings=settings, **kwargs) for cls in AGENT_CLASSES]


def register_all(db: Session, settings: Settings | None = None) -> list[AgentRecord]:
    settings = settings or get_settings()
    return [agent.ensure_registered(db) for agent in all_agents(settings)]
