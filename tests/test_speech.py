"""Wispr Flow adapter (HTTP stubbed) and the real ffmpeg intake path."""

import base64
import shutil
import subprocess

import httpx
import pytest

from app.agents import intake
from app.speech import asr


class FakeResp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body
        self.text = str(body)

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            req = httpx.Request("POST", asr.WISPR_URL)
            raise httpx.HTTPStatusError(
                "err", request=req, response=httpx.Response(self.status_code, request=req)
            )


@pytest.fixture
def wispr(monkeypatch):
    monkeypatch.setenv("WISPR_API_KEY", "test-key")
    monkeypatch.delenv("WISPR_API_URL", raising=False)
    monkeypatch.delenv("BOLKISAN_SPEECH_MODE", raising=False)
    calls = []

    def install(responses):
        def post(url, json, headers, timeout):
            calls.append({"url": url, "json": json, "headers": headers})
            return responses.pop(0)

        monkeypatch.setattr(asr.httpx, "post", post)
        return calls

    return install


def test_wispr_request_shape_and_result(wispr):
    calls = wispr([FakeResp(200, {"text": "ধানের পাতায় দাগ পড়েছে", "detected_language": "bn"})])
    res = asr.transcribe(b"RIFF-fake-wav", "bn")
    body = calls[0]["json"]
    assert calls[0]["url"] == asr.WISPR_URL
    assert calls[0]["headers"]["Authorization"] == "Bearer test-key"
    assert body["language"] == ["bn"]  # Bengali always passed explicitly
    assert base64.b64decode(body["audio"]) == b"RIFF-fake-wav"
    assert "ধান" in body["context"]["dictionary_context"]
    assert res.text.startswith("ধানের") and res.provider == "wispr" and res.confidence >= 0.6


def test_wispr_wrong_detected_language_lowers_confidence(wispr):
    wispr([FakeResp(200, {"text": "some english words here", "detected_language": "en"})])
    assert asr.transcribe(b"x", "hi").confidence < 0.6


def test_wispr_retries_legacy_schema_once(wispr):
    calls = wispr(
        [
            FakeResp(422, {"detail": "properties field required"}),
            FakeResp(200, {"text": "गेहूं में माहू लगा है", "detected_language": "hi"}),
        ]
    )
    res = asr.transcribe(b"x", "hi")
    assert calls[1]["json"]["properties"]["language"] == "hi"
    assert res.text == "गेहूं में माहू लगा है"


def test_wispr_without_key_fails_cleanly(monkeypatch):
    monkeypatch.delenv("WISPR_API_KEY", raising=False)
    monkeypatch.delenv("BOLKISAN_SPEECH_MODE", raising=False)
    from app.config import KeyNotSet

    with pytest.raises(KeyNotSet):
        asr.transcribe(b"x", "hi")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_intake_converts_browser_audio_and_calls_wispr(wispr, tmp_path):
    # 2 s of tone encoded like the browser's MediaRecorder output (webm/opus)
    clip = tmp_path / "note.webm"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=f=300:d=2",
            "-c:a",
            "libopus",
            str(clip),
        ],
        check=True,
    )
    calls = wispr([FakeResp(200, {"text": "धान के पत्ते पीले हो गए हैं", "detected_language": "hi"})])
    res = intake.transcribe_audio(clip.read_bytes(), "hi")
    assert res.ok and res.text.startswith("धान")
    wav = base64.b64decode(calls[0]["json"]["audio"])
    assert wav[:4] == b"RIFF" and int.from_bytes(wav[24:28], "little") == 16000  # 16 kHz wav


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_intake_rejects_too_short_audio(wispr, tmp_path):
    clip = tmp_path / "short.webm"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=f=300:d=0.4",
            "-c:a",
            "libopus",
            str(clip),
        ],
        check=True,
    )
    wispr([])
    res = intake.transcribe_audio(clip.read_bytes(), "hi")
    assert not res.ok and res.reason == "too_short"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_mic_without_wispr_says_type_instead_not_noise(monkeypatch, tmp_path):
    from app.pipeline import Incoming, handle

    monkeypatch.setenv("BOLKISAN_SPEECH_MODE", "mock")
    clip = tmp_path / "note.webm"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=f=300:d=2",
            "-c:a",
            "libopus",
            str(clip),
        ],
        check=True,
    )
    sid = "test-mic-nokey-01"
    handle(sid, Incoming(kind="choice", text="lang:bn"))
    out = handle(sid, Incoming(kind="audio", data=clip.read_bytes(), mime="audio/webm"))
    assert "লিখে পাঠান" in out[0]["text"]  # "please type it", not "find a quiet place"


def test_odia_uses_sarvam_voice(monkeypatch):
    import base64

    import httpx

    from app.speech import tts

    monkeypatch.delenv("BOLKISAN_SPEECH_MODE", raising=False)
    monkeypatch.setenv("ODIA_VOICE_API_KEY", "abc123-not-a-real-key-but-not-a-placeholder")
    sent = {}

    def fake_post(url, json, headers, timeout):
        sent.update(url=url, json=json, headers=headers)
        return httpx.Response(200, json={"audios": [base64.b64encode(b"RIFFwav").decode()]})

    monkeypatch.setattr(tts.httpx, "post", fake_post)
    assert tts.synthesize("ନମସ୍କାର", "or") == b"RIFFwav"
    assert sent["url"] == "https://api.sarvam.ai/text-to-speech"
    assert sent["json"]["language_code"] == "od-IN" and sent["json"]["text"] == "ନମସ୍କାର"
    assert "api-subscription-key" in sent["headers"]


def test_odia_without_sarvam_key_falls_back_to_text(monkeypatch):
    from app.speech import tts

    monkeypatch.delenv("BOLKISAN_SPEECH_MODE", raising=False)
    monkeypatch.delenv("ODIA_VOICE_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)  # old name, still read
    assert tts.synthesize("ନମସ୍କାର", "or") is None  # simulator then says "key not set"


def _silent_wav(seconds: float) -> bytes:
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * seconds))
    return buf.getvalue()


def test_odia_speech_goes_to_sarvam(monkeypatch):
    import httpx

    from app.speech import asr

    monkeypatch.delenv("BOLKISAN_SPEECH_MODE", raising=False)
    monkeypatch.setenv("ODIA_VOICE_API_KEY", "abc123-not-a-real-key-but-not-a-placeholder")
    sent = {}

    def fake_post(url, headers, data, files, timeout):
        sent.update(url=url, headers=headers, data=data, size=len(files["file"][1]))
        return httpx.Response(
            200,
            json={"transcript": "ଧାନ ପତ୍ରରେ ଦାଗ", "language_code": "od-IN"},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(asr.httpx, "post", fake_post)
    res = asr.transcribe(_silent_wav(40), "or")
    assert res.text == "ଧାନ ପତ୍ରରେ ଦାଗ" and res.provider == "sarvam" and res.confidence >= 0.6
    assert sent["url"] == "https://api.sarvam.ai/speech-to-text"
    assert sent["data"]["language_code"] == "od-IN" and "api-subscription-key" in sent["headers"]
    assert sent["size"] < 16000 * 2 * 30  # trimmed under Sarvam's 30-second limit


def test_odia_speech_without_sarvam_key_says_key_not_set(monkeypatch):
    import pytest

    from app import config
    from app.speech import asr

    monkeypatch.delenv("BOLKISAN_SPEECH_MODE", raising=False)
    monkeypatch.delenv("ODIA_VOICE_API_KEY", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)  # old name, still read
    with pytest.raises(config.KeyNotSet):
        asr.transcribe(_silent_wav(2), "or")
