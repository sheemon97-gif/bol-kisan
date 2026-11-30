"""Voice intake: audio -> transcript, with the noise / duration rules from the PRD."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app import config
from app.models import ASRResult
from app.speech import asr, convert


@dataclass
class IntakeResult:
    ok: bool
    text: str = ""
    reason: str = ""  # too_short | low_confidence | asr_error
    truncated: bool = False
    asr: ASRResult | None = None


def transcribe_audio(data: bytes, lang: str) -> IntakeResult:
    cfg = config.languages()
    threshold = cfg["confidence_threshold"]
    try:
        seconds = convert.duration_seconds(data)
        if seconds < cfg["min_audio_seconds"]:
            return IntakeResult(ok=False, reason="too_short")
        truncated = seconds > cfg["max_audio_seconds"]
        wav = convert.to_wav16k(data, cfg["max_audio_seconds"])
        res = asr.transcribe(wav, lang)
        if res.confidence < threshold:
            # retry once on denoised audio
            res = asr.transcribe(
                convert.to_wav16k(data, cfg["max_audio_seconds"], denoise=True), lang
            )
    except (convert.AudioError, asr.ASRError) as e:
        return IntakeResult(ok=False, reason=f"asr_error: {e}")
    if res.confidence < threshold:
        return IntakeResult(ok=False, reason="low_confidence", asr=res)
    return IntakeResult(ok=True, text=res.text, truncated=truncated, asr=res)


SCRIPTS = {
    "devanagari": re.compile(r"[ऀ-ॿ]"),
    "bengali": re.compile(r"[ঀ-৿]"),
    "odia": re.compile(r"[଀-୿]"),
}


def detect_script(text: str) -> str | None:
    counts = {name: len(rx.findall(text)) for name, rx in SCRIPTS.items()}
    best = max(counts, key=counts.get)
    return best if counts[best] >= 3 else None


def _has(text: str, phrases: list[str]) -> bool:
    t = text.lower().strip()
    return any(p.lower() in t for p in phrases)


def is_emergency(text: str) -> bool:
    return _has(text, config.shared_line("emergency_words"))


def is_delete_request(text: str, lang: str) -> bool:
    return _has(text, config.words(lang, "delete_phrases"))


def yes_or_no(text: str, lang: str) -> bool | None:
    """True / False for a short yes or no reply, None if the farmer said something else."""
    t = " ".join(re.sub(r"[।.!?,]", " ", text.lower()).split())
    if not t or len(t.split()) > 4:
        return None

    def match(key: str) -> bool:
        return any(
            t == w.lower() or w.lower() in t.split() or (" " in w and w.lower() in t)
            for w in config.words(lang, key)
        )

    if match("no_words"):
        return False
    if match("yes_words"):
        return True
    return None
