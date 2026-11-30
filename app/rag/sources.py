"""data/sources.yaml lookup."""

from __future__ import annotations

from functools import lru_cache

import yaml

from app.config import DATA_DIR


@lru_cache
def sources() -> dict[str, dict]:
    raw = yaml.safe_load((DATA_DIR / "sources.yaml").read_text(encoding="utf-8")) or {}
    return {s["id"]: s for s in raw.get("sources", [])}


def short_name(source_id: str, lang: str = "hi") -> str:
    """'niphm-rice-ipm:p12:3' -> the card name in the farmer's script (falls back to Hindi)."""
    base = source_id.split(":", 1)[0]
    name = sources().get(base, {}).get("short_name", base)
    if isinstance(name, dict):
        return name.get(lang) or name.get("hi") or base
    return name
