"""
Embedding operations via LM Studio (Qwen3 0.6B, 1024 dims).

Handles:
- Single and batch embedding requests
- Cosine similarity (numpy-accelerated with pure-Python fallback)
- Graceful degradation when LM Studio is unavailable
"""

import json
import math
import requests
from typing import Optional

from . import config

# Try numpy for fast vector ops; fall back to pure Python
try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    Embed a list of texts via LM Studio. Handles batching automatically.

    Returns list of embedding vectors (each 1024-dim float list).
    Raises ConnectionError if LM Studio is unreachable.
    """
    all_embeddings = []

    for i in range(0, len(texts), config.EMBEDDING_BATCH_SIZE):
        batch = texts[i : i + config.EMBEDDING_BATCH_SIZE]
        try:
            resp = requests.post(
                config.LM_STUDIO_URL,
                json={"model": config.EMBEDDING_MODEL, "input": batch},
                headers={"Content-Type": "application/json"},
                timeout=60,
            )
            resp.raise_for_status()
        except requests.ConnectionError:
            raise ConnectionError(
                f"LM Studio not reachable at {config.LM_STUDIO_URL}. "
                "Ensure it's running with the embedding model loaded."
            )
        except requests.HTTPError as e:
            raise RuntimeError(f"LM Studio embedding error: {e} — {resp.text}")

        data = resp.json()
        # Sort by index to maintain input order
        items = sorted(data["data"], key=lambda x: x["index"])
        all_embeddings.extend([item["embedding"] for item in items])

    return all_embeddings


def embed_single(text: str) -> list[float]:
    """Embed a single text string. Convenience wrapper."""
    return embed_texts([text])[0]


# ── Cosine similarity ─────────────────────────────────────────────────────────

def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two vectors."""
    if HAS_NUMPY:
        va = np.array(a)
        vb = np.array(b)
        dot = np.dot(va, vb)
        norm = np.linalg.norm(va) * np.linalg.norm(vb)
        return float(dot / norm) if norm > 0 else 0.0
    else:
        return _cosine_similarity_pure(a, b)


def _cosine_similarity_pure(a: list[float], b: list[float]) -> float:
    """Pure-Python cosine similarity fallback."""
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def max_similarity(
    query_embedding: list[float],
    corpus_embeddings: list[list[float]],
) -> float:
    """
    Find the maximum cosine similarity between a query and a corpus of embeddings.
    Returns 0.0 if corpus is empty.
    """
    if not corpus_embeddings:
        return 0.0

    if HAS_NUMPY:
        q = np.array(query_embedding)
        # Stack corpus into matrix for vectorized computation
        C = np.array(corpus_embeddings)
        dots = C @ q
        norms = np.linalg.norm(C, axis=1) * np.linalg.norm(q)
        # Avoid division by zero
        norms = np.where(norms == 0, 1.0, norms)
        sims = dots / norms
        return float(np.max(sims))
    else:
        return max(cosine_similarity(query_embedding, e) for e in corpus_embeddings)


def pairwise_similarity_matrix(
    embeddings: list[list[float]],
) -> list[tuple[int, int, float]]:
    """
    Compute upper-triangle pairwise cosine similarities.

    Returns list of (i, j, similarity) tuples where i < j,
    sorted by similarity descending.
    """
    n = len(embeddings)
    pairs = []

    if HAS_NUMPY and n > 0:
        M = np.array(embeddings)
        norms = np.linalg.norm(M, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        M_norm = M / norms
        # Full similarity matrix
        sim_matrix = M_norm @ M_norm.T

        for i in range(n):
            for j in range(i + 1, n):
                pairs.append((i, j, float(sim_matrix[i, j])))
    else:
        for i in range(n):
            for j in range(i + 1, n):
                sim = cosine_similarity(embeddings[i], embeddings[j])
                pairs.append((i, j, sim))

    pairs.sort(key=lambda x: x[2], reverse=True)
    return pairs


def parse_embedding(embedding_text: Optional[str]) -> Optional[list[float]]:
    """Parse a JSON-encoded embedding string from SQLite. Returns None if invalid."""
    if not embedding_text:
        return None
    try:
        return json.loads(embedding_text)
    except (json.JSONDecodeError, TypeError):
        return None
