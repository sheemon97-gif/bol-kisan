"""Recorded sample conversations, offered only when ANTHROPIC_API_KEY is not set.

data/samples.json is written by `python -m scripts.record_samples` from the real pipeline, so
every recorded answer already passed the safety checker. It holds bot replies only: no keys,
audio or session data. Playback is stateless: each button carries the next turn number.
Every playback is labelled as a recorded sample so nobody mistakes it for a live answer.
"""

from __future__ import annotations

import json
from functools import lru_cache

from app import config, safety_data
from app.config import DATA_DIR

PATH = DATA_DIR / "samples.json"
PREFIX = "sample:"

OFFER = "🔑 Key not set. Live answers are off. Tap a sample problem below to see a conversation recorded from the live app."
START = "📋 Recorded sample (key not set). This answer was recorded earlier from the live app."
UNVERIFIED = "⚠️ Demo only: the dose below has not yet been verified against the official source. Do not use it in the field."
END = "📋 End of the recorded sample. Try another one:"


@lru_cache
def _all() -> dict[str, dict]:
    try:
        rows = json.loads(PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return {r["id"]: r for r in rows}


def for_language(lang: str) -> list[dict]:
    return [s for s in _all().values() if s["language"] == lang]


def offer_items(lang: str, notice: str = OFFER) -> list[dict]:
    """The notice plus one button per sample in this language (label = the farmer's problem)."""
    samples = for_language(lang)
    if not samples:
        return []
    return [
        {"kind": "text", "text": notice, "role": "system"},
        {
            "kind": "choices",
            "choices": [{"id": f"{PREFIX}{s['id']}:0", "label": s["problem"]} for s in samples],
        },
    ]


def is_sample_choice(text: str) -> bool:
    return text.startswith(PREFIX)


def has_unverified_dose(dose: str) -> bool:
    """True unless every product in this dose line comes from a row marked verified=yes."""
    if not dose.strip() or dose.strip() == "—":
        return False
    rows = [u for u in safety_data.approved_uses() if u.product in dose]
    return not rows or any(not u.verified for u in rows)


def _label_doses(bot: list[dict], lang: str) -> list[dict]:
    """Put the 'demo only, not verified' warning on the card and in front of the spoken dose."""
    dose = next((m["card"]["dose"] for m in bot if m["kind"] == "card"), "")
    if not has_unverified_dose(dose):
        return bot
    warn = config.line(lang, "dose_unverified")
    out = []
    for m in bot:
        if m["kind"] == "card":
            m = {**m, "card": {**m["card"], "dose": f"{warn} {dose}"}}
        elif m["kind"] == "speak" and dose in m["text"]:
            m = {**m, "text": m["text"].replace(dose, f"{warn} {dose}")}
        out.append(m)
    return [{"kind": "text", "text": UNVERIFIED, "role": "system"}, *out]


def play(choice: str) -> tuple[str | None, list[dict]]:
    """Replies for `sample:<id>:<turn>`. Returns (language, items)."""
    try:
        sid, turn = choice[len(PREFIX) :].rsplit(":", 1)
        sample, n = _all()[sid], int(turn)
        bot = sample["turns"][n]["bot"]
    except (KeyError, ValueError, IndexError):
        return None, []
    lang = sample["language"]
    items = [{"kind": "text", "text": START, "role": "system"}] if n == 0 else []
    nxt = sample["turns"][n + 1] if n + 1 < len(sample["turns"]) else None
    bot = _label_doses(bot, lang)
    shown = {m["text"] for m in bot if m["kind"] == "text"}
    for m in bot:
        if m["kind"] != "choices":
            items.append(m)
            if m["kind"] == "speak" and m["text"] not in shown:
                # The spoken answer, printed as in the live app.
                items.append({"kind": "text", "text": m["text"], "role": "bot"})
        elif nxt:
            # Only the button the recording took, so the replay cannot go off the recorded path.
            items.append(
                {
                    "kind": "choices",
                    "choices": [{"id": f"{PREFIX}{sid}:{n + 1}", "label": nxt["farmer"]}],
                }
            )
    if nxt is None:
        items += offer_items(lang, END)
    return lang, items
