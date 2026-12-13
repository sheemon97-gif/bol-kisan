"""Speech adapters (HTTP stubbed): Sarvam for hi/bn/or with the browser as the hi/bn fallback,
the optional Wispr Flow adapter, and the real ffmpeg intake path."""

import base64
import shutil
import subprocess

import httpx
import pytest

from app import config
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
    res = asr._wispr(b"RIFF-fake-wav", "bn")
    body = calls[0]["json"]
    assert calls[0]["url"] == asr.WISPR_URL
    assert calls[0]["headers"]["Authorization"] == "Bearer test-key"
    assert body["language"] == ["bn"]  # Bengali always passed explicitly
    assert base64.b64decode(body["audio"]) == b"RIFF-fake-wav"
    assert "ধান" in body["context"]["dictionary_context"]
    assert res.text.startswith("ধানের") and res.provider == "wispr" and res.confidence >= 0.6


def test_wispr_wrong_detected_language_lowers_confidence(wispr):
    wispr([FakeResp(200, {"text": "some english words here", "detected_language": "en"})])
    assert asr._wispr(b"x", "hi").confidence < 0.6


def test_wispr_retries_legacy_schema_once(wispr):
    calls = wispr(
        [
            FakeResp(422, {"detail": "properties field required"}),
            FakeResp(200, {"text": "गेहूं में माहू लगा है", "detected_language": "hi"}),
        ]
    )
    res = asr._wispr(b"x", "hi")
    assert calls[1]["json"]["properties"]["language"] == "hi"
    assert res.text == "गेहूं में माहू लगा है"


def test_wispr_without_key_fails_cleanly(monkeypatch):
    monkeypatch.delenv("WISPR_API_KEY", raising=False)
    monkeypatch.delenv("BOLKISAN_SPEECH_MODE", raising=False)
    from app.config import KeyNotSet

    with pytest.raises(KeyNotSet):
        asr._wispr(b"x", "hi")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_intake_converts_browser_audio_and_calls_sarvam(monkeypatch, tmp_path):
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
    sent = sarvam_stt(
        monkeypatch, {"transcript": "धान के पत्ते पीले हो गए हैं", "language_code": "hi-IN"}
    )
    res = intake.transcribe_audio(clip.read_bytes(), "hi")
    assert res.ok and res.text.startswith("धान") and res.asr.provider == "sarvam"
    wav = sent["wav"]
    assert wav[:4] == b"RIFF" and int.from_bytes(wav[24:28], "little") == 16000  # 16 kHz wav
    assert sent["data"]["language_code"] == "hi-IN"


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


def _tone(tmp_path, seconds=2):
    clip = tmp_path / "note.webm"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=f=300:d={seconds}"]
        + ["-c:a", "libopus", str(clip)],
        check=True,
    )
    return clip.read_bytes()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_server_voice_off_hindi_bengali_switch_to_chrome_odia_types(monkeypatch, tmp_path):
    from app.pipeline import Incoming, handle

    monkeypatch.setenv("BOLKISAN_SPEECH_MODE", "mock")
    clip = _tone(tmp_path)
    handle("test-mic-nokey-01", Incoming(kind="choice", text="lang:bn"))
    out = handle("test-mic-nokey-01", Incoming(kind="audio", data=clip, mime="audio/webm"))
    assert {"kind": "mic_fallback", "bcp47": "bn-IN"} in out
    assert any(m.get("text") == config.line("bn", "voice_retry") for m in out)  # not "quiet place"
    handle("test-mic-nokey-02", Incoming(kind="choice", text="lang:or"))
    out = handle("test-mic-nokey-02", Incoming(kind="audio", data=clip, mime="audio/webm"))
    assert not any(m["kind"] == "mic_fallback" for m in out)  # Chrome cannot hear Odia
    assert "ଲେଖି ପଠାନ୍ତୁ" in out[0]["text"]  # "please type it"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_sarvam_failure_for_hindi_switches_to_chrome(monkeypatch, tmp_path):
    from app.pipeline import Incoming, handle

    monkeypatch.delenv("BOLKISAN_SPEECH_MODE", raising=False)
    monkeypatch.setenv("ODIA_VOICE_API_KEY", "abc123-not-a-real-key-but-not-a-placeholder")

    def down(*a, **k):
        raise httpx.ConnectError("sarvam down")

    monkeypatch.setattr(asr.httpx, "post", down)
    monkeypatch.setattr("app.speech.tts.httpx.post", down)
    handle("test-mic-down-01", Incoming(kind="choice", text="lang:hi"))
    out = handle(
        "test-mic-down-01", Incoming(kind="audio", data=_tone(tmp_path), mime="audio/webm")
    )
    assert {"kind": "mic_fallback", "bcp47": "hi-IN"} in out
    assert out[-1] == {"kind": "speak", "text": config.line("hi", "voice_retry"), "bcp47": "hi-IN"}


def sarvam_stt(monkeypatch, body):
    monkeypatch.delenv("BOLKISAN_SPEECH_MODE", raising=False)
    monkeypatch.setenv("ODIA_VOICE_API_KEY", "abc123-not-a-real-key-but-not-a-placeholder")
    sent = {}

    def fake_post(url, headers, data, files, timeout):
        sent.update(url=url, data=data, wav=files["file"][1])
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(asr.httpx, "post", fake_post)
    return sent


@pytest.mark.parametrize("lang,code", [("hi", "hi-IN"), ("bn", "bn-IN"), ("or", "od-IN")])
def test_every_language_listens_with_sarvam(monkeypatch, lang, code):
    sent = sarvam_stt(monkeypatch, {"transcript": "धान ধান ଧାନ", "language_code": code})
    res = asr.transcribe(_silent_wav(2), lang)
    assert res.provider == "sarvam" and sent["data"]["language_code"] == code


@pytest.mark.parametrize("lang,code", [("hi", "hi-IN"), ("bn", "bn-IN"), ("or", "od-IN")])
def test_every_language_speaks_with_sarvam(monkeypatch, lang, code):
    from app.speech import tts

    monkeypatch.delenv("BOLKISAN_SPEECH_MODE", raising=False)
    monkeypatch.setenv("ODIA_VOICE_API_KEY", "abc123-not-a-real-key-but-not-a-placeholder")
    sent = {}

    def fake_post(url, json, headers, timeout):
        sent.update(json)
        return httpx.Response(200, json={"audios": [base64.b64encode(b"RIFFwav").decode()]})

    monkeypatch.setattr(tts.httpx, "post", fake_post)
    assert tts.synthesize("नमस्ते", lang) == b"RIFFwav" and sent["language_code"] == code


@pytest.mark.parametrize("failure", ["no key", "service down"])
def test_hindi_bengali_reply_falls_back_to_browser_voice(monkeypatch, failure):
    from app.pipeline import Out

    monkeypatch.delenv("BOLKISAN_SPEECH_MODE", raising=False)
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    if failure == "no key":
        monkeypatch.delenv("ODIA_VOICE_API_KEY", raising=False)
    else:
        monkeypatch.setenv("ODIA_VOICE_API_KEY", "abc123-not-a-real-key-but-not-a-placeholder")
        monkeypatch.setattr("app.speech.tts.httpx.post", lambda *a, **k: httpx.Response(500))
    for lang, bcp47 in [("hi", "hi-IN"), ("bn", "bn-IN")]:
        out = Out(lang=lang)
        out.audio("नमस्ते")
        assert out.items == [{"kind": "speak", "text": "नमस्ते", "bcp47": bcp47}]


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
