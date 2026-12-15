"""Deterministic, dependency-free embeddings for semantic memory.

OpenAI embeddings are used when a key is present. Otherwise a stable
hashing embedder (feature hashing over character/word n-grams) gives
useful similarity without any network or model download. This keeps the
system fully working offline.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Iterable

DIM = 256


def _tokens(text: str) -> list[str]:
    text = (text or "").lower()
    words = re.findall(r"[a-z0-9]+", text)
    grams: list[str] = list(words)
    for w in words:
        for n in (3, 4):
            if len(w) >= n:
                for i in range(len(w) - n + 1):
                    grams.append(w[i : i + n])
    if not grams:
        grams = [text[:8] or "empty"]
    return grams


def embed(text: str, dim: int = DIM) -> list[float]:
    vec = [0.0] * dim
    for tok in _tokens(text):
        h = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(h[:4], "big") % dim
        sign = 1.0 if (h[4] & 1) == 0 else -1.0
        vec[idx] += sign
    # L2 normalize
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return float(sum(x * y for x, y in zip(a, b)))


def to_json(vec: list[float]) -> str:
    return json.dumps([round(v, 6) for v in vec])


def from_json(raw: str | None) -> list[float]:
    try:
        v = json.loads(raw or "[]")
        if isinstance(v, list) and len(v) == DIM:
            return [float(x) for x in v]
    except (json.JSONDecodeError, ValueError, TypeError):
        pass
    return [0.0] * DIM


def embed_many(texts: Iterable[str]) -> list[list[float]]:
    return [embed(t) for t in texts]
