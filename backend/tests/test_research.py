"""Research safety and evidence storage."""
from __future__ import annotations

from app.models import AgentMemory, KnowledgeItem
from app.services import memory
from app.services.research import fetch_page, html_to_text, run_research


def test_html_to_text_strips_markup():
    text = html_to_text("<html><style>.x{color:red}</style><body><h1>Hello</h1><script>alert(1)</script><p>World</p></body></html>")
    assert "Hello" in text
    assert "World" in text
    assert "alert" not in text
    assert "<" not in text


def test_fetch_page_blocks_private_addresses(settings):
    for url in ("http://127.0.0.1/", "http://localhost/", "http://10.0.0.5/admin", "file:///etc/passwd"):
        result = fetch_page(url, settings)
        assert "error" in result


def test_research_stores_sources_and_memory(db, settings, fake_search):
    result = run_research(db, query="invoicing pain", provider=fake_search, settings=settings, read_pages=False)
    db.commit()
    assert result.ok
    assert len(result.sources) == 3
    assert db.query(KnowledgeItem).count() == 3
    rows = db.query(AgentMemory).filter_by(agent_slug="research", scope="short_term").all()
    assert any("research:" in row.key for row in rows)
    stored = memory.search_knowledge(db, "invoicing")
    assert stored
    assert stored[0].source_url.startswith("https://")


def test_research_deduplicates_urls(db, settings):
    class DuplicateSearch:
        name = "dup"

        def search(self, query, max_results):
            from app.services.research import SearchResult

            item = SearchResult(title="Same", url="https://example.com/a", snippet="pricing tool")
            return [item, item, item]

    result = run_research(db, query="x", provider=DuplicateSearch(), settings=settings, read_pages=False)
    assert len(result.sources) == 1
    assert db.query(KnowledgeItem).count() == 1


def test_research_without_provider_reports_error(db, settings):
    result = run_research(db, query="anything", provider=None, settings=settings)
    assert not result.ok
    assert "no search provider" in result.error
    assert db.query(KnowledgeItem).count() == 0
