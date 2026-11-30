"""Hybrid search: Postgres full-text + pgvector, merged with reciprocal rank fusion.

Without DATABASE_URL it falls back to keyword search over data/passages.jsonl
(app/rag/local_search.py). Returns [] when nothing relevant is found, so the
orchestrator escalates instead of guessing.
"""

from __future__ import annotations

import logging
from functools import lru_cache

from app.config import env

log = logging.getLogger(__name__)

TOP_K = 4
CANDIDATES = 20
RRF_K = 60
STATE_BOOST = 0.01


@lru_cache
def _embedder():
    from sentence_transformers import SentenceTransformer  # optional dep: `uv sync --extra rag`

    return SentenceTransformer("BAAI/bge-m3")


def embed(texts: list[str]) -> list[list[float]]:
    return _embedder().encode(texts, normalize_embeddings=True).tolist()


def _connect():
    url = env("DATABASE_URL")
    if not url:
        return None
    import psycopg
    from pgvector.psycopg import register_vector

    conn = psycopg.connect(url, connect_timeout=3)
    register_vector(conn)
    return conn


def rrf(rankings: list[list[str]], k: int = RRF_K) -> dict[str, float]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, cid in enumerate(ranking):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank + 1)
    return scores


def search(query_en: str, query_local: str, crop: str, state: str) -> list[dict]:
    if not env("DATABASE_URL"):
        from app.rag import local_search

        return local_search.search(f"{query_en} {query_local}", crop, state)
    try:
        conn = _connect()
    except Exception as e:  # noqa: BLE001
        log.warning("RAG db unavailable: %s", e)
        return []
    if conn is None:
        return []
    filt = "crop = %(crop)s AND (valid_until IS NULL OR valid_until >= current_date)"
    params = {"crop": crop, "q": f"{query_en} {query_local}", "n": CANDIDATES}
    with conn:
        kw = conn.execute(
            f"SELECT id FROM chunks WHERE {filt} AND tsv @@ plainto_tsquery('simple', %(q)s) "
            "ORDER BY ts_rank(tsv, plainto_tsquery('simple', %(q)s)) DESC LIMIT %(n)s",
            params,
        ).fetchall()
        rankings = [[r[0] for r in kw]]
        try:
            import numpy as np

            params["v"] = np.array(embed([f"{query_en}\n{query_local}"])[0])
            vec = conn.execute(
                f"SELECT id FROM chunks WHERE {filt} ORDER BY embedding <=> %(v)s LIMIT %(n)s",
                params,
            ).fetchall()
            rankings.append([r[0] for r in vec])
        except Exception as e:  # noqa: BLE001 - keyword-only if embeddings unavailable
            log.warning("vector search skipped: %s", e)
        scores = rrf(rankings)
        if not scores:
            return []
        rows = conn.execute(
            "SELECT id, source_id, state, page, text, gloss_en FROM chunks WHERE id = ANY(%(ids)s)",
            {"ids": list(scores)},
        ).fetchall()
    for r in rows:  # own state's university first
        if r[2] == state:
            scores[r[0]] += STATE_BOOST
    rows.sort(key=lambda r: scores[r[0]], reverse=True)
    return [
        {"source_id": r[0], "page": r[3], "text": r[4][:1500], "gloss_en": (r[5] or "")[:800]}
        for r in rows[:TOP_K]
    ]
