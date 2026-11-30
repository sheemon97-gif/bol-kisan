"""Database-free keyword search (BM25) over data/passages.jsonl.

Used when DATABASE_URL is not set. Each line of passages.jsonl is one verbatim passage:
{"id", "source_id", "page", "crop", "pest_or_disease", "state", "language", "text", "gloss_en"}
Build the file with `python -m app.rag.build_passages`.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from functools import lru_cache

from app.config import DATA_DIR

PASSAGES = DATA_DIR / "passages.jsonl"
K1, B = 1.5, 0.75
STOP = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "has",
    "have",
    "in",
    "is",
    "it",
    "its",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "was",
    "were",
    "will",
    "with",
    "which",
    "into",
    "than",
    "then",
    "also",
    "may",
    "can",
    "should",
    "per",
    "not",
    "no",
}


def tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9ऀ-෿]+", (text or "").lower())
    out = []
    for w in words:
        if w in STOP or len(w) < 2:
            continue
        out.append(w[:-1] if len(w) > 4 and w.endswith("s") else w)  # crude plural folding
    return out


@lru_cache
def _index(path: str = str(PASSAGES)):
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            rows = [json.loads(ln) for ln in f if ln.strip()]
    except FileNotFoundError:
        pass
    docs = []
    for r in rows:
        toks = tokens(
            " ".join([r.get("pest_or_disease") or "", r.get("text", ""), r.get("gloss_en") or ""])
        )
        docs.append((r, Counter(toks), len(toks)))
    df: Counter = Counter()
    for _, tf, _ in docs:
        df.update(tf.keys())
    avg = sum(n for *_, n in docs) / len(docs) if docs else 1.0
    return docs, df, avg


def search(
    query: str,
    crop: str,
    state: str = "",
    top_k: int = 4,
    path: str | None = None,
    min_score: float = 3.0,
) -> list[dict]:
    docs, df, avg = _index(path or str(PASSAGES))
    n = len(docs)
    q = set(tokens(query))
    scored = []
    for r, tf, length in docs:
        if crop and r.get("crop") not in (crop, "all"):
            continue
        score = 0.0
        for t in q:
            f = tf.get(t)
            if not f:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            score += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * length / avg))
        if score and state and r.get("state") == state:
            score *= 1.1
        if score >= min_score:
            scored.append((score, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "source_id": r["id"],
            "page": r.get("page"),
            "text": r["text"][:1500],
            "score": round(s, 2),
        }
        for s, r in scored[:top_k]
    ]
