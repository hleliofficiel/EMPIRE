"""Internet research with real search APIs and a source limit.

Providers: Tavily, Google Programmable Search, SerpAPI. If none is configured
the service reports that, and the research agent raises an owner request for
search API access instead of inventing market data.

Page fetching blocks private addresses (SSRF), checks robots.txt and caps the
download size.
"""
from __future__ import annotations

import html
import ipaddress
import re
import socket
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..logging_setup import get_logger
from ..models import KnowledgeItem
from . import memory

log = get_logger(__name__)

MAX_PAGE_BYTES = 400_000
MAX_TEXT_CHARS = 12_000


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str


@dataclass
class ResearchResult:
    query: str
    sources: list[SearchResult] = field(default_factory=list)
    pages: list[dict] = field(default_factory=list)
    knowledge: list[KnowledgeItem] = field(default_factory=list)
    error: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.sources)


class SearchProvider(Protocol):
    name: str

    def search(self, query: str, max_results: int) -> list[SearchResult]: ...


class TavilyProvider:
    name = "tavily"

    def __init__(self, api_key: str):
        self.api_key = api_key

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        response = httpx.post(
            "https://api.tavily.com/search",
            json={
                "api_key": self.api_key,
                "query": query,
                "max_results": max_results,
                "search_depth": "basic",
            },
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        return [
            SearchResult(
                title=item.get("title", "")[:300],
                url=item.get("url", ""),
                snippet=(item.get("content") or "")[:2000],
            )
            for item in data.get("results", [])
            if item.get("url")
        ]


class GoogleCSEProvider:
    name = "google_cse"

    def __init__(self, api_key: str, cx: str):
        self.api_key = api_key
        self.cx = cx

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        response = httpx.get(
            "https://www.googleapis.com/customsearch/v1",
            params={"key": self.api_key, "cx": self.cx, "q": query, "num": min(max_results, 10)},
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        return [
            SearchResult(
                title=item.get("title", "")[:300],
                url=item.get("link", ""),
                snippet=(item.get("snippet") or "")[:2000],
            )
            for item in data.get("items", [])
            if item.get("link")
        ]


class SerpAPIProvider:
    name = "serpapi"

    def __init__(self, api_key: str):
        self.api_key = api_key

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        response = httpx.get(
            "https://serpapi.com/search.json",
            params={"q": query, "api_key": self.api_key, "num": max_results, "engine": "google"},
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        return [
            SearchResult(
                title=item.get("title", "")[:300],
                url=item.get("link", ""),
                snippet=(item.get("snippet") or "")[:2000],
            )
            for item in data.get("organic_results", [])
            if item.get("link")
        ]


def get_search_provider(settings: Settings | None = None) -> SearchProvider | None:
    settings = settings or get_settings()
    if settings.tavily_api_key:
        return TavilyProvider(settings.tavily_api_key)
    if settings.google_cse_api_key and settings.google_cse_cx:
        return GoogleCSEProvider(settings.google_cse_api_key, settings.google_cse_cx)
    if settings.serpapi_api_key:
        return SerpAPIProvider(settings.serpapi_api_key)
    return None


# --------------------------------------------------------------------------- #
# Safe page fetch
# --------------------------------------------------------------------------- #
def _is_public_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror:
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved:
            return False
    return True


def _robots_allows(url: str, user_agent: str) -> bool:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    parser = RobotFileParser()
    parser.set_url(robots_url)
    try:
        response = httpx.get(robots_url, timeout=10, headers={"User-Agent": user_agent})
        if response.status_code >= 400:
            return True
        parser.parse(response.text.splitlines())
        return parser.can_fetch(user_agent, url)
    except Exception:
        # If robots.txt is unreachable we do not block, but we never bypass a block.
        return True


_TAG_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.S | re.I)
_STRIP_RE = re.compile(r"<[^>]+>")


def html_to_text(raw: str) -> str:
    without_scripts = _TAG_RE.sub(" ", raw)
    text = _STRIP_RE.sub(" ", without_scripts)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_TEXT_CHARS]


def fetch_page(url: str, settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    if not _is_public_url(url):
        return {"url": url, "error": "blocked: non-public or invalid URL"}
    if not _robots_allows(url, settings.research_user_agent):
        return {"url": url, "error": "blocked by robots.txt"}
    try:
        with httpx.stream(
            "GET",
            url,
            headers={"User-Agent": settings.research_user_agent},
            timeout=20,
            follow_redirects=True,
        ) as response:
            if response.status_code >= 400:
                return {"url": url, "error": f"HTTP {response.status_code}"}
            content_type = response.headers.get("content-type", "")
            if "html" not in content_type and "text" not in content_type:
                return {"url": url, "error": f"unsupported content type {content_type}"}
            chunks, total = [], 0
            for chunk in response.iter_bytes():
                chunks.append(chunk)
                total += len(chunk)
                if total >= MAX_PAGE_BYTES:
                    break
        raw = b"".join(chunks).decode("utf-8", errors="replace")
        return {"url": url, "status": response.status_code, "text": html_to_text(raw)}
    except Exception as exc:
        return {"url": url, "error": str(exc)[:200]}


def run_research(
    db: Session,
    *,
    query: str,
    agent_slug: str = "research",
    provider: SearchProvider | None = None,
    settings: Settings | None = None,
    max_sources: int | None = None,
    read_pages: bool = True,
) -> ResearchResult:
    settings = settings or get_settings()
    provider = provider or get_search_provider(settings)
    if provider is None:
        return ResearchResult(query=query, error="no search provider configured")

    limit = max_sources or settings.research_max_sources
    try:
        sources = provider.search(query, limit)[:limit]
    except Exception as exc:
        log.warning("search failed", extra={"extra_data": {"provider": provider.name, "error": str(exc)}})
        return ResearchResult(query=query, error=f"search failed: {str(exc)[:200]}")

    # De-duplicate by URL.
    seen: set[str] = set()
    unique: list[SearchResult] = []
    for source in sources:
        if source.url in seen:
            continue
        seen.add(source.url)
        unique.append(source)

    pages: list[dict] = []
    if read_pages:
        for source in unique[: max(1, limit // 2)]:
            page = fetch_page(source.url, settings)
            pages.append(page)

    result = ResearchResult(query=query, sources=unique, pages=pages)
    for source in unique:
        item = memory.add_knowledge(
            db,
            title=source.title or source.url,
            content=source.snippet,
            source_url=source.url,
            tags=f"research,{provider.name}",
            author=agent_slug,
        )
        result.knowledge.append(item)
    memory.remember(
        db,
        agent_slug,
        key=f"research:{query[:120]}",
        value={"sources": [s.url for s in unique], "query": query},
        scope="short_term",
    )
    return result
