"""Recorded samples: offered only without ANTHROPIC_API_KEY, clearly labelled, and safe to publish."""

import json
import re

import pytest

from app import config, samples
from app.pipeline import Incoming, handle

KEY_VARS = [
    "ANTHROPIC_API_KEY",
    "WISPR_API_KEY",
    "ODIA_VOICE_API_KEY",
    "SARVAM_API_KEY",
    "DATABASE_URL",
    "BOLKISAN_ALLOW_UNVERIFIED",
]


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    for k in KEY_VARS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("BOLKISAN_SPEECH_MODE", "mock")


def _choice_ids(items):
    return [c["id"] for m in items if m["kind"] == "choices" for c in m["choices"]]


def _texts(items):
    return [m["text"] for m in items if m["kind"] == "text"]


@pytest.mark.parametrize("lang", ["hi", "bn", "or"])
def test_every_language_has_samples_with_an_answer_card(lang):
    rows = samples.for_language(lang)
    assert rows, f"no samples for {lang}"
    assert any(m["kind"] == "card" for s in rows for t in s["turns"] for m in t["bot"])


def test_samples_file_holds_no_keys_or_audio():
    raw = samples.PATH.read_text(encoding="utf-8")
    assert not re.search(r"sk-ant-|api[_-]?key|Bearer |audio_b64", raw, re.IGNORECASE)
    for s in json.loads(raw):
        for t in s["turns"]:
            assert all(m["kind"] in {"text", "speak", "card", "choices"} for m in t["bot"])


def test_no_key_language_pick_offers_samples():
    out = handle("sample-test-001", Incoming(kind="choice", text="lang:hi"))
    assert config.line("hi", "ask_problem") in _texts(out)
    assert samples.OFFER in _texts(out)
    ids = _choice_ids(out)
    assert ids and all(i.startswith("sample:hi-") and i.endswith(":0") for i in ids)


def test_typed_problem_without_key_offers_samples():
    handle("sample-test-002", Incoming(kind="choice", text="lang:bn"))
    out = handle("sample-test-002", Incoming(kind="text", text="ধানে পোকা"))
    assert samples.OFFER in _texts(out)
    assert all(i.startswith("sample:bn-") for i in _choice_ids(out))


def test_with_key_no_samples_are_offered(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    out = handle("sample-test-003", Incoming(kind="choice", text="lang:hi"))
    assert samples.OFFER not in _texts(out) and not _choice_ids(out)


def test_replay_is_labelled_and_follows_only_the_recorded_path():
    s = next(r for r in samples.for_language("hi") if len(r["turns"]) > 1)
    sid = "sample-test-004"
    handle(sid, Incoming(kind="choice", text="lang:hi"))
    out = handle(sid, Incoming(kind="choice", text=f"sample:{s['id']}:0"))
    assert out[0] == {"kind": "text", "text": samples.START, "role": "system"}
    assert _choice_ids(out) == [f"sample:{s['id']}:1"]  # one button: the recorded answer
    n = 1
    while True:
        out = handle(sid, Incoming(kind="choice", text=f"sample:{s['id']}:{n}"))
        assert samples.START not in _texts(out)
        if n == len(s["turns"]) - 1:
            break
        assert _choice_ids(out) == [f"sample:{s['id']}:{n + 1}"]
        n += 1
    assert samples.END in _texts(out)  # last turn: labelled end + other samples
    assert all(i.endswith(":0") for i in _choice_ids(out))


@pytest.mark.parametrize(
    "bad", ["sample:", "sample:nope:0", "sample:hi-paddy-blast:99", "sample:x:y"]
)
def test_bad_sample_choice_is_ignored(bad):
    handle("sample-test-005", Incoming(kind="choice", text="lang:hi"))
    assert handle("sample-test-005", Incoming(kind="choice", text=bad)) == []
