"""Loads config/languages.yaml, config/lines.yaml and the glossary."""

from __future__ import annotations

import csv
import os
import re
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
VAR_DIR = ROOT / "var"

KCC_NUMBER = "1800-180-1551"


def _load_dotenv() -> None:
    """Minimal .env loader so `make dev` works without extra tooling."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            key, val = line.split("=", 1)
            os.environ.setdefault(key.strip(), val.strip())


_load_dotenv()


@lru_cache
def languages() -> dict:
    return yaml.safe_load((CONFIG_DIR / "languages.yaml").read_text())


def lang_cfg(lang: str) -> dict:
    return languages()["languages"][lang]


def supported_languages() -> list[str]:
    return list(languages()["languages"].keys())


PLACEHOLDER = re.compile(r"^(replace[-_ ]?me|changeme|your[-_].*|<.*>|x+|\.\.\.)$", re.IGNORECASE)


# Older names still accepted, so an existing .env keeps working after a rename.
ALIASES = {"ODIA_VOICE_API_KEY": "SARVAM_API_KEY"}


def env(name: str, default: str | None = None) -> str | None:
    """Read a setting. Empty values and placeholders (replace-me, <...>) count as not set,
    so copying .env.example to .env never sends fake keys to a real API."""
    val = (os.getenv(name) or "").strip()
    if not val or PLACEHOLDER.match(val):
        return env(ALIASES[name], default) if name in ALIASES else default
    return val


# Keys whose absence turns a feature off (shown as "key not set" in the app).
KEYS = {
    "ANTHROPIC_API_KEY": "answers (read-back, diagnosis, reply)",
    "WISPR_API_KEY": "voice input (speech-to-text)",
    "ODIA_VOICE_API_KEY": "Odia voice (listening and replies)",
}


def key_set(name: str) -> bool:
    return env(name) is not None


class KeyNotSet(Exception):
    def __init__(self, name: str):
        super().__init__(f"{name} not set")
        self.name = name


def speech_mode() -> str:
    return (env("BOLKISAN_SPEECH_MODE") or "").lower()


@lru_cache
def _lines() -> dict:
    return yaml.safe_load((CONFIG_DIR / "lines.yaml").read_text())


def line(lang: str, key: str, **fmt) -> str:
    text = _lines()[lang][key]
    return text.format(**fmt) if fmt else text


def label(lang: str, key: str) -> str:
    return _lines()[lang]["labels"][key]


def words(lang: str, key: str) -> list[str]:
    return _lines()[lang][key]


def shared_line(key: str):
    return _lines()[key]


@lru_cache
def glossary() -> list[dict]:
    path = ROOT / "glossary" / "agri_terms.csv"
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


GLOSSARY_COLUMN = {"bho": "bhojpuri", "bn": "bengali", "hi": "hindi", "or": "odia"}


def glossary_hints(lang: str) -> str:
    """Compact 'local term = english (type)' list for prompts."""
    col = GLOSSARY_COLUMN.get(lang, "hindi")
    rows = []
    for r in glossary():
        local = (r.get(col) or "").strip()
        variants = (r.get("roman_variants") or "").strip()
        if local or variants:
            terms = " / ".join(t for t in [local, variants.replace("|", " / ")] if t)
            rows.append(f"{terms} = {r['english']} ({r['type']})")
    return "\n".join(rows)
