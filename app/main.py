"""FastAPI app: the web simulator and its API. WhatsApp /webhook is v1."""

from __future__ import annotations

import logging

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app import config, store
from app.config import ROOT
from app.pipeline import Incoming, handle

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

app = FastAPI(title="Bol Kisan POC")

MAX_UPLOAD = 16 * 1024 * 1024
KINDS = {"text", "audio", "image", "choice"}


@app.get("/")
def index() -> FileResponse:
    # no-store: a browser must never show an old copy of the simulator after a change.
    return FileResponse(ROOT / "static" / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.get("/sim/status")
def sim_status() -> dict:
    """What is configured, so the simulator can say "key not set" instead of failing later."""
    import shutil

    keys = {name: ("set" if config.key_set(name) else "key not set") for name in config.KEYS}
    voice_in = (
        config.speech_mode() != "mock"
        and config.key_set("WISPR_API_KEY")
        and bool(shutil.which("ffmpeg"))
    )
    return {
        "keys": keys,
        "features": {name: config.KEYS[name] for name in config.KEYS},
        "voice_input": voice_in,
        # "server": Wispr transcribes the recording. "browser": no Wispr key (or mock mode), so
        # the simulator uses Chrome's speech recognition and sends the words as typed text.
        "voice_mode": "server" if voice_in else "browser",
        # Languages the server can transcribe itself (e.g. Odia): the simulator
        # records audio for these even when everything else uses Chrome's recognition.
        "server_voice_bcp47": _server_voice_langs(),
        "answers": config.key_set("ANTHROPIC_API_KEY"),
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "search": "postgres" if config.env("DATABASE_URL") else "local passages",
    }


def _server_voice_langs() -> list[str]:
    import shutil

    if config.speech_mode() == "mock" or not shutil.which("ffmpeg"):
        return []
    need = {"wispr": "WISPR_API_KEY", "sarvam": "ODIA_VOICE_API_KEY"}
    out = []
    for code in config.supported_languages():
        cfg = config.lang_cfg(code)
        key = need.get(cfg["asr"]["provider"])
        if key and config.key_set(key):
            out.append(cfg["bcp47"])
    return out


@app.post("/sim/message")
def sim_message(
    session_id: str = Form(..., min_length=8, max_length=64),
    kind: str = Form(...),
    text: str = Form(""),
    file: UploadFile | None = File(None),  # noqa: B008 - FastAPI dependency pattern
) -> dict:
    # Sync endpoint: FastAPI runs it in a threadpool, so blocking SDK calls are fine.
    if kind not in KINDS:
        raise HTTPException(400, "bad kind")
    data, mime = b"", ""
    if file is not None:
        data = file.file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "file too large")
        mime = (file.content_type or "").split(";")[0]
    if kind in ("audio", "image") and not data:
        raise HTTPException(400, "file required")
    messages = handle(session_id, Incoming(kind=kind, text=text[:2000], data=data, mime=mime))
    lang = store.sessions.get(session_id).language
    # bcp47 lets the browser listen in the farmer's language when it does the speech-to-text.
    return {"messages": messages, "bcp47": config.lang_cfg(lang).get("bcp47") if lang else None}
