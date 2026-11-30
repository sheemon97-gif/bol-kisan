"""Hackathon rule: the app starts and shows its main screen with no .env and no real keys;
features that need a key say "key not set"."""

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.pipeline import Incoming, handle

KEY_VARS = [
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "WISPR_API_KEY",
    "ODIA_VOICE_API_KEY",
    "SARVAM_API_KEY",
    "DATABASE_URL",
    "BOLKISAN_SPEECH_MODE",
    "BOLKISAN_ALLOW_UNVERIFIED",
]


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    for k in KEY_VARS:
        monkeypatch.delenv(k, raising=False)


def test_main_screen_and_status_without_keys():
    c = TestClient(app)
    page = c.get("/")
    assert page.status_code == 200 and "Bol Kisan" in page.text
    st = c.get("/sim/status").json()
    assert st["keys"] == {
        "ANTHROPIC_API_KEY": "key not set",
        "WISPR_API_KEY": "key not set",
        "ODIA_VOICE_API_KEY": "key not set",
    }
    assert st["answers"] is False and st["voice_input"] is False
    assert st["search"] == "local passages"


def test_language_pick_goes_straight_to_problem_question_without_keys():
    c = TestClient(app)
    r = c.post("/sim/message", data={"session_id": "nokey-0000001", "kind": "text", "text": ""})
    assert r.json()["messages"][1]["kind"] == "choices"
    r = c.post(
        "/sim/message", data={"session_id": "nokey-0000001", "kind": "choice", "text": "lang:hi"}
    )
    assert r.json()["messages"][0]["text"] == config.line("hi", "ask_problem")


def test_typed_problem_without_anthropic_key_says_key_not_set():
    sid = "nokey-0000002"
    handle(sid, Incoming(kind="choice", text="lang:bn"))
    out = handle(sid, Incoming(kind="text", text="ধানের পাতায় দাগ"))
    assert out[0]["role"] == "system" and "Key not set" in out[0]["text"]
    assert "1800-180-1551" not in out[0]["text"]  # not a fake escalation


@pytest.mark.parametrize(
    "value", ["", "replace-me", "REPLACE_ME", "<your key>", "your-anthropic-key", "xxxx"]
)
def test_placeholders_count_as_not_set(monkeypatch, value):
    monkeypatch.setenv("ANTHROPIC_API_KEY", value)
    assert not config.key_set("ANTHROPIC_API_KEY")


def test_real_looking_value_counts_as_set(monkeypatch):
    monkeypatch.setenv("WISPR_API_KEY", "abc123-not-a-real-key-but-not-a-placeholder")
    assert config.key_set("WISPR_API_KEY")


def test_without_wispr_key_voice_falls_back_to_browser():
    st = TestClient(app).get("/sim/status").json()
    assert st["voice_mode"] == "browser"


def test_with_wispr_key_and_ffmpeg_voice_stays_on_server(monkeypatch):
    import shutil

    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    monkeypatch.setenv("WISPR_API_KEY", "abc123-not-a-real-key-but-not-a-placeholder")
    assert TestClient(app).get("/sim/status").json()["voice_mode"] == "server"


def test_reply_carries_farmer_language_for_browser_recognition():
    c = TestClient(app)
    sid = "nokey-0000003"
    r = c.post("/sim/message", data={"session_id": sid, "kind": "text", "text": ""})
    assert r.json()["bcp47"] is None  # no language picked yet
    r = c.post("/sim/message", data={"session_id": sid, "kind": "choice", "text": "lang:bn"})
    assert r.json()["bcp47"] == "bn-IN"


@pytest.mark.parametrize("lang,word", [("hi", "गूगल"), ("bn", "গুগল")])
def test_consent_says_speech_goes_to_outside_service(lang, word):
    assert word in config.line(lang, "consent")


def test_server_voice_languages_follow_keys(monkeypatch):
    import shutil

    c = TestClient(app)
    assert c.get("/sim/status").json()["server_voice_bcp47"] == []
    if shutil.which("ffmpeg"):
        monkeypatch.setenv("ODIA_VOICE_API_KEY", "abc123-not-a-real-key-but-not-a-placeholder")
        assert c.get("/sim/status").json()["server_voice_bcp47"] == ["or-IN"]
