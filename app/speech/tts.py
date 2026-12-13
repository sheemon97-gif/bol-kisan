"""Text-to-speech router.

Returns wav bytes from a server-side voice, or None. When it returns None the pipeline
sends a `speak` item and the simulator reads the text aloud with the browser's built-in
voice (hi-IN / bn-IN). Provider per language comes from config/languages.yaml:
  browser - no server voice (default for the demo; zero setup)
  syspin  - self-hosted IISc SYSPIN server, POST /synthesize {text, language, voice} -> wav
  sarvam  - Sarvam AI Bulbul, for Hindi, Bengali and Odia. ODIA_VOICE_API_KEY. Without the key
            or on failure, Hindi and Bengali fall back to the browser voice; Odia to text.
            POST https://api.sarvam.ai/text-to-speech, header api-subscription-key,
            {text (<= 2500 chars), language_code e.g. od-IN, model} -> {"audios": [base64 wav]}
"""

from __future__ import annotations

import base64
import logging

import httpx

from app import config

log = logging.getLogger(__name__)


SARVAM_URL = "https://api.sarvam.ai/text-to-speech"
SARVAM_MAX_CHARS = 2500


def _sarvam(text: str, lang: str, cfg: dict) -> bytes:
    key = config.env("ODIA_VOICE_API_KEY")
    if key is None:
        raise config.KeyNotSet("ODIA_VOICE_API_KEY")
    body = {
        "text": text[:SARVAM_MAX_CHARS],
        "language_code": cfg.get("language_code") or config.lang_cfg(lang)["bcp47"],
        "model": "bulbul:v3",
        "pace": 0.95,
    }
    r = httpx.post(SARVAM_URL, json=body, headers={"api-subscription-key": key}, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(f"sarvam {r.status_code}: {r.text[:200]}")
    return base64.b64decode(r.json()["audios"][0])


def _syspin(text: str, lang: str, cfg: dict) -> bytes:
    voice = cfg.get("voice", "female")
    url = (config.env("SYSPIN_TTS_URL") or "http://localhost:8100").rstrip("/")
    r = httpx.post(
        f"{url}/synthesize", json={"text": text, "language": lang, "voice": voice}, timeout=60
    )
    r.raise_for_status()
    return r.content


PROVIDERS = {"syspin": _syspin, "sarvam": _sarvam}


def synthesize(text: str, lang: str) -> bytes | None:
    if config.speech_mode() == "mock":
        return None
    cfg = config.lang_cfg(lang)["tts"]
    for name in filter(None, [cfg["provider"], cfg.get("fallback")]):
        fn = PROVIDERS.get(name)
        if fn is None:
            continue
        try:
            return fn(text, lang, cfg)
        except config.KeyNotSet as e:  # no key: the browser voice (if any) reads it instead
            log.info("TTS %s off for %s: %s", name, lang, e)
        except Exception as e:  # noqa: BLE001 - TTS failure must never break the reply
            log.warning("TTS %s failed for %s: %s", name, lang, e)
    return None
