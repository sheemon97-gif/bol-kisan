"""Speech-to-text router. Provider per language comes from config/languages.yaml.

Wispr Flow REST API (api-docs.wisprflow.ai):
  POST https://platform-api.wisprflow.ai/api/v1/dash/api
  Authorization: Bearer <WISPR_API_KEY>
  JSON {"audio": <base64 16 kHz wav>, "language": ["hi"], "context": {...}}
  -> {"id", "text", "detected_language", "total_time", "generated_tokens"}
No confidence score is returned, so confidence is estimated (see wispr_confidence).

Sarvam AI (docs.sarvam.ai), used for Hindi, Bengali and Odia (ODIA_VOICE_API_KEY):
  POST https://api.sarvam.ai/speech-to-text, header api-subscription-key
  multipart: file (wav), language_code (od-IN), model (saaras:v4), mode=transcribe
  -> {"request_id", "transcript", "language_code"}. Max 30 s per request.

"browser" in the config means Chrome's speech recognition in the page: it is not a server
provider, so the chain skips it here and the pipeline tells the page to switch to it.
"""

from __future__ import annotations

import base64
import io
import logging
import wave

import httpx

from app import config
from app.models import ASRResult

log = logging.getLogger(__name__)

WISPR_URL = "https://platform-api.wisprflow.ai/api/v1/dash/api"
WISPR_MAX_BYTES = 25 * 1024 * 1024


class ASRError(Exception):
    pass


def heuristic_confidence(text: str) -> float:
    """For providers without a score: empty / very short text is low confidence."""
    t = text.strip()
    if not t:
        return 0.0
    return 0.3 if len(t) < 6 else 0.8


def wispr_confidence(text: str, requested: str, detected: str | None) -> float:
    conf = heuristic_confidence(text)
    if detected and detected.lower()[:2] != requested:
        conf = min(conf, 0.4)  # transcribed as another language: let the farmer re-record
    return conf


def _dictionary(lang: str) -> list[str]:
    """Glossary words for this language, sent as Wispr dictionary context."""
    col = config.GLOSSARY_COLUMN.get(lang, "hindi")
    words: list[str] = []
    for r in config.glossary():
        words += [w for w in [(r.get(col) or "").strip(), (r.get("english") or "").strip()] if w]
    return sorted(set(words))[:200]


def _wispr(wav: bytes, lang: str) -> ASRResult:
    key = config.env("WISPR_API_KEY")
    if key is None:
        raise config.KeyNotSet("WISPR_API_KEY")
    if len(wav) > WISPR_MAX_BYTES:
        raise ASRError("audio over Wispr's 25 MB limit")
    url = config.env("WISPR_API_URL") or WISPR_URL
    audio = base64.b64encode(wav).decode()
    # One language in the list forces transcription into it. Wispr cannot auto-detect
    # Bengali, so the farmer's saved language is always sent.
    body = {
        "audio": audio,
        "language": [lang],
        "context": {
            "app": {"name": "Bol Kisan", "type": "other"},
            "dictionary_context": _dictionary(lang),
        },
    }
    headers = {"Authorization": f"Bearer {key}"}
    try:
        r = httpx.post(url, json=body, headers=headers, timeout=60)
        if r.status_code in (400, 422) and "audio data" not in r.text:
            # The docs' OpenAPI schema still shows the legacy `properties` form; try it once.
            legacy = {"audio": audio, "properties": {"language": lang, "app_type": "other"}}
            r = httpx.post(url, json=legacy, headers=headers, timeout=60)
        r.raise_for_status()
        data = r.json()
    except (httpx.HTTPError, ValueError) as e:
        detail = getattr(getattr(e, "response", None), "text", "")[:200]
        raise ASRError(f"wispr: {e} {detail}") from e
    text = (data.get("text") or "").strip()
    detected = data.get("detected_language")
    return ASRResult(
        text=text,
        language=lang,
        provider="wispr",
        confidence=wispr_confidence(text, lang, detected),
    )


SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
SARVAM_MAX_SECONDS = 29  # the REST API takes up to 30 s


def _first_seconds(wav: bytes, seconds: int) -> bytes:
    with wave.open(io.BytesIO(wav)) as r:
        params, frames = r.getparams(), r.readframes(r.getframerate() * seconds)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams(params)
        w.writeframes(frames)
    return out.getvalue()


def _sarvam(wav: bytes, lang: str) -> ASRResult:
    key = config.env("ODIA_VOICE_API_KEY")
    if key is None:
        raise config.KeyNotSet("ODIA_VOICE_API_KEY")
    cfg = config.lang_cfg(lang)
    code = cfg["asr"].get("language_code") or cfg["bcp47"]
    data = {
        "language_code": code,
        "model": "saaras:v4",
        "mode": "transcribe",
    }
    try:
        r = httpx.post(
            SARVAM_STT_URL,
            headers={"api-subscription-key": key},
            data=data,
            files={"file": ("note.wav", _first_seconds(wav, SARVAM_MAX_SECONDS), "audio/wav")},
            timeout=60,
        )
        r.raise_for_status()
        body = r.json()
    except (httpx.HTTPError, ValueError, wave.Error) as e:
        detail = getattr(getattr(e, "response", None), "text", "")[:200]
        raise ASRError(f"sarvam: {e} {detail}") from e
    text = (body.get("transcript") or "").strip()
    detected = body.get("language_code") or ""
    conf = heuristic_confidence(text)
    if detected and not detected.startswith(code[:2]):
        conf = min(conf, 0.4)  # heard as another language: let the farmer re-record
    return ASRResult(text=text, language=lang, provider="sarvam", confidence=conf)


def _mock(wav: bytes, lang: str) -> ASRResult:
    raise ASRError("mock ASR cannot transcribe audio - type the message instead")


PROVIDERS = {"wispr": _wispr, "sarvam": _sarvam, "mock": _mock}


def transcribe(wav: bytes, lang: str) -> ASRResult:
    cfg = config.lang_cfg(lang)["asr"]
    chain = ["mock"] if config.speech_mode() == "mock" else [cfg["provider"], cfg.get("fallback")]
    errors = []
    for name in filter(None, chain):
        if name not in PROVIDERS:  # "browser": done in the page, not here
            continue
        try:
            return PROVIDERS[name](wav, lang)
        except ASRError as e:
            log.warning("ASR %s failed for %s: %s", name, lang, e)
            errors.append(f"{name}: {e}")
    raise ASRError("; ".join(errors))
