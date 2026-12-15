"""Test configuration. Environment is set before any app import."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="empire-tests-"))

os.environ.update(
    {
        "ENVIRONMENT": "test",
        "SECRET_KEY": "test-secret-key-not-for-production",
        "DATABASE_URL": f"sqlite:///{_TMP / 'test.db'}",
        "DATA_DIR": str(_TMP / "data"),
        "SANDBOX_ROOT": str(_TMP / "sandbox"),
        "AUTONOMOUS_ENABLED": "false",
        "OPENING_BALANCE_CENTS": "100000",
        "MIN_RESERVE_CENTS": "10000",
        "AUTO_SPEND_LIMIT_CENTS": "5000",
        "AUTO_SPEND_ENABLED": "false",
        "OWNER_PASSWORD": "test-owner-password",
        "OWNER_TELEGRAM_ID": "12345",
        "TELEGRAM_BOT_TOKEN": "test-bot-token",
        "TELEGRAM_POLLING": "false",
        "RESEARCH_READ_PAGES": "false",
        "AI_MONTHLY_BUDGET_USD": "10",
        "TAX_RATE_PCT": "0",
        "PAYMENT_FEE_PCT": "2.9",
        "PAYMENT_FEE_FIXED_CENTS": "30",
        "PROFIT_OWNER_PCT": "40",
        "PROFIT_RESERVE_PCT": "20",
        "PROFIT_REINVEST_PCT": "30",
        "PROFIT_INNOVATION_PCT": "10",
    }
)

import pytest  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import Base, get_engine, get_session_factory, init_db  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _database():
    init_db(get_settings())
    yield


@pytest.fixture()
def db():
    Base.metadata.drop_all(bind=get_engine())
    Base.metadata.create_all(bind=get_engine())
    session = get_session_factory(get_settings())()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def settings():
    return get_settings()


class FakeSearch:
    """Deterministic search provider for tests. No network access."""

    name = "fake"

    def __init__(self, results=None):
        self.results = results or [
            {
                "title": "Small teams need a simple invoicing tool",
                "url": "https://example.com/invoicing-demand",
                "snippet": "Owners of small teams ask for an affordable invoicing tool. They check pricing and subscription options before they buy.",
            },
            {
                "title": "Freelancers report billing pain",
                "url": "https://example.com/billing-pain",
                "snippet": "Freelancers say manual invoices cost them time each month and they would pay for automation.",
            },
            {
                "title": "Agencies look for billing automation",
                "url": "https://example.com/billing-automation",
                "snippet": "Agencies want a tool that automates invoices and pricing plans for their customers.",
            },
        ]

    def search(self, query: str, max_results: int):
        from app.services.research import SearchResult

        return [
            SearchResult(title=r["title"], url=r["url"], snippet=r["snippet"])
            for r in self.results[:max_results]
        ]


@pytest.fixture()
def fake_search():
    return FakeSearch()
