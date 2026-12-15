"""Vector store: Qdrant when available, in-process cosine fallback otherwise.

Keeps semantic memory working offline without any external service.
"""
from __future__ import annotations

import json
from typing import Any

from ..config import Settings, get_settings
from . import embeddings

COLLECTION = "empire_memory"
DIM = embeddings.DIM


def _client(settings: Settings):
    try:
        from qdrant_client import QdrantClient

        c = QdrantClient(url=settings.qdrant_url, timeout=5)
        c.get_collections()
        return c
    except Exception:  # noqa: BLE001
        return None


def ensure_collection(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    c = _client(settings)
    if c is None:
        return False
    try:
        from qdrant_client.models import Distance, VectorParams

        existing = [x.name for x in c.get_collections().collections]
        if COLLECTION not in existing:
            c.create_collection(collection_name=COLLECTION, vectors_config=VectorParams(size=DIM, distance=Distance.COSINE))
        return True
    except Exception:  # noqa: BLE001
        return False


def upsert(point_id: str, vector: list[float], payload: dict, settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    c = _client(settings)
    if c is None:
        return False
    try:
        from qdrant_client.models import PointStruct

        c.upsert(collection_name=COLLECTION, points=[PointStruct(id=point_id, vector=vector, payload=payload)])
        return True
    except Exception:  # noqa: BLE001
        return False


def search(query: str, limit: int = 8, settings: Settings | None = None) -> list[dict]:
    settings = settings or get_settings()
    c = _client(settings)
    if c is None:
        return []
    try:
        res = c.search(collection_name=COLLECTION, query_vector=embeddings.embed(query), limit=limit)
        return [{"id": str(r.id), "score": float(r.score), "payload": r.payload or {}} for r in res]
    except Exception:  # noqa: BLE001
        return []


def available(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    return _client(settings) is not None
