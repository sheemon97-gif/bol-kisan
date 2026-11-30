"""data/sources.yaml lookup."""

from __future__ import annotations

from functools import lru_cache

import yaml

from app.config import DATA_DIR


@lru_cache
def sources() -> dict[str, dict]:
    raw = yaml.safe_load((DATA_DIR / "sources.yaml").read_text(encoding="utf-8")) or {}
    return {s["id"]: s for s in raw.get("sources", [])}


def short_name(source_id: str) -> str:
    """'bau-sabour-paddy-pop:p12:3' -> 'BAU Sabour, paddy PoP'"""
    base = source_id.split(":", 1)[0]
    return sources().get(base, {}).get("short_name", base)
