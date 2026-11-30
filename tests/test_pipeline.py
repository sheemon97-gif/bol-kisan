"""End-to-end step machine with LLM calls stubbed and speech in mock mode."""

from pathlib import Path

import pytest

from app import config, safety_data, store
from app.agents import composer, orchestrator, readback
from app.models import Action, Composed, Diagnosis, ReadbackResult, Slots
from app.pipeline import Incoming, handle

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("BOLKISAN_SPEECH_MODE", "mock")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(store, "VAR_DIR", tmp_path)
    approved = safety_data.approved_uses(FIX / "approved_uses.csv")
    banned = safety_data.banned(FIX / "banned_pesticides.csv")
    monkeypatch.setattr(safety_data, "approved_uses", lambda path=None: approved)
    monkeypatch.setattr(safety_data, "banned", lambda path=None: banned)
    monkeypatch.setattr(
        readback,
        "extract",
        lambda text, lang, **kw: ReadbackResult(
            is_farming="loan" not in text,
            crop_key="paddy",
            slots=Slots(
                crop="paddy", symptom="spindle-shaped spots on leaves", since_when="1 week"
            ),
            readback="आप कह रहे हैं कि धान के पत्तों पर धब्बे हैं, एक हफ्ते से।",
        ),
    )
    monkeypatch.setattr(
        composer.llm,
        "parse",
        lambda *a, **k: Composed(
            voice_script="धान में झुलसा रोग लग रहा है।",
            card_problem="धान में झुलसा",
            card_action="खेत में पानी बनाए रखें",
        ),
    )


def _orch(diag):
    def run(slots, crop_key, transcript, lang, vision=None):
        allowed = {"niphm-rice-ipm:p20:0"}
        allowed.update(r.source_id for r in safety_data.find_approved(crop_key, "blast"))
        return orchestrator.OrchestratorResult(diag, allowed)

    return run


GOOD = Diagnosis(
    diagnosis="Likely paddy blast",
    pest_or_disease="blast",
    confidence=0.8,
    needs_expert=False,
    actions=[
        Action(kind="cultural", text="Keep water in the field.", source_id="niphm-rice-ipm:p20:0"),
        Action(
            kind="chemical",
            text="Spray the approved fungicide.",
            product="TESTFUNGICIDE 75 WP",
            source_id="cibrc-major-uses",
        ),
    ],
    source_ids=["niphm-rice-ipm:p20:0", "cibrc-major-uses"],
)


def talk(sid, *msgs):
    out = []
    for kind, text in msgs:
        out = handle(sid, Incoming(kind=kind, text=text))
    return out


def kinds(items):
    return [m["kind"] for m in items]


def test_happy_path_hindi(monkeypatch):
    monkeypatch.setattr(orchestrator, "run", _orch(GOOD))
    sid = "test-happy-0001"
    first = handle(sid, Incoming(kind="text"))
    assert kinds(first) == ["text", "choices"]  # language menu
    assert [c["id"] for c in first[1]["choices"]] == ["lang:hi", "lang:bn", "lang:or"]
    ask = talk(sid, ("choice", "lang:hi"))  # no terms: straight to the problem question
    assert ask[0]["text"] == config.line("hi", "ask_problem")
    rb = talk(sid, ("text", "धान के पत्तों पर धब्बे हैं एक हफ्ते से"))
    assert "सही है?" in rb[0]["text"]
    talk(sid, ("choice", "yes"))
    final = talk(sid, ("choice", "photo:skip"))
    card = next(m["card"] for m in final if m["kind"] == "card")
    assert "9 ग्राम" in card["dose"] and "21 दिन" in card["dose"]
    assert "धान IPM" in card["source"]
    speak = next(m for m in final if m["kind"] == "speak")  # browser reads the reply aloud
    assert speak["bcp47"] == "hi-IN" and "9 ग्राम" in speak["text"]


def test_low_confidence_escalates_with_kcc(monkeypatch):
    monkeypatch.setattr(orchestrator, "run", _orch(GOOD.model_copy(update={"confidence": 0.3})))
    sid = "test-escalate-01"
    final = talk(
        sid,
        ("choice", "lang:bn"),
        ("text", "ধানের পাতায় দাগ"),
        ("choice", "yes"),
        ("choice", "photo:skip"),
    )
    assert "1800-180-1551" in final[0]["text"]
    assert not any(m["kind"] == "card" for m in final)


def test_two_misses_then_skip_photo_escalates(monkeypatch):
    sid = "test-misses-0001"
    talk(sid, ("choice", "lang:hi"), ("text", "धान में धब्बे"))
    out = talk(sid, ("choice", "no"))
    assert kinds(out) == ["text", "choices"]  # which part is wrong?
    talk(sid, ("choice", "slot:symptom"), ("text", "पत्तों पर धब्बे"))
    out = talk(sid, ("choice", "no"))
    assert any(c["id"] == "photo:skip" for m in out if m["kind"] == "choices" for c in m["choices"])
    final = talk(sid, ("choice", "photo:skip"))
    assert "1800-180-1551" in final[0]["text"]


def test_off_topic_and_emergency_and_delete():
    sid = "test-misc-000001"
    talk(sid, ("choice", "lang:hi"))
    assert "खेती" in talk(sid, ("text", "mujhe loan chahiye"))[0]["text"]
    assert "108" in talk(sid, ("text", "bhai ne zeher pi liya"))[0]["text"]
    talk(sid, ("text", "mera data hatao"))
    assert store.sessions.get(sid).language is None  # session wiped


def test_consent_line_comes_back_when_switched_on(monkeypatch):
    monkeypatch.setitem(config.languages(), "ask_consent", True)
    out = talk("test-consent-on1", ("choice", "lang:hi"))
    assert "मंज़ूर" in out[0]["text"]


def test_odia_pick_asks_problem_in_odia():
    out = talk("test-odia-000001", ("choice", "lang:or"))
    assert out[0]["text"] == config.line("or", "ask_problem")
    assert next(m for m in out if m["kind"] == "speak")["bcp47"] == "or-IN"


def test_photo_offer_gives_camera_upload_and_skip():
    sid = "test-photo-btn01"
    talk(sid, ("choice", "lang:hi"), ("text", "धान में धब्बे"))
    out = talk(sid, ("choice", "yes"))
    ids = [c["id"] for m in out if m["kind"] == "choices" for c in m["choices"]]
    assert ids == ["photo:camera", "photo:upload", "photo:skip"]


def test_odia_script_offers_switch_after_two_notes():
    sid = "test-odia-switch"
    talk(sid, ("choice", "lang:hi"))
    talk(sid, ("text", "ଧାନ ପତ୍ରରେ ଦାଗ ହୋଇଛି"))
    out = talk(sid, ("text", "ଧାନ ପତ୍ରରେ ଦାଗ ହୋଇଛି"))
    assert any(c["id"] == "lang:or" for m in out if m["kind"] == "choices" for c in m["choices"])


def _answered(monkeypatch, sid):
    calls = []

    def run(*args, **kwargs):
        calls.append(args)
        return _orch(GOOD)(*args, **kwargs)

    monkeypatch.setattr(orchestrator, "run", run)
    final = talk(
        sid,
        ("choice", "lang:hi"),
        ("text", "धान के पत्तों पर धब्बे हैं"),
        ("choice", "yes"),
        ("choice", "photo:skip"),
    )
    return final, calls


def test_answer_ends_with_okay_or_add_more(monkeypatch):
    final, _ = _answered(monkeypatch, "test-feedback-01")
    assert final[-2]["text"] == config.line("hi", "satisfied_q")
    assert [c["id"] for c in final[-1]["choices"]] == ["after:ok", "after:more"]
    out = talk("test-feedback-01", ("choice", "after:ok"))
    assert out[0]["text"] == config.line("hi", "thanks")


def test_add_more_details_answers_again_with_them(monkeypatch):
    sid = "test-feedback-02"
    _, calls = _answered(monkeypatch, sid)
    out = talk(sid, ("choice", "after:more"))
    assert out[0]["text"] == config.line("hi", "add_context")
    again = talk(sid, ("text", "पौधे 40 दिन के हैं, आधा खेत प्रभावित"))
    assert len(calls) == 2 and "40 दिन" in calls[1][2]  # transcript sent to the orchestrator
    assert any(m["kind"] == "card" for m in again)
    assert again[-1]["kind"] == "choices"  # asks again: okay or add more


def _compose_with(monkeypatch, texts):
    it = iter(texts)
    calls = []

    def parse(*a, **k):
        calls.append(1)
        return Composed(voice_script=next(it), card_problem="रोग", card_action="खेत साफ रखें")

    monkeypatch.setattr(composer.llm, "parse", parse)
    return calls


def _answer(monkeypatch, sid):
    monkeypatch.setattr(orchestrator, "run", _orch(GOOD))
    handle(sid, Incoming("choice", "lang:hi"))
    handle(sid, Incoming("text", "धान के पत्तों पर धब्बे"))
    handle(sid, Incoming("choice", "yes"))
    return handle(sid, Incoming("choice", "photo:skip"))


def test_unsafe_wording_is_retried_once(monkeypatch):
    calls = _compose_with(monkeypatch, ["दस ग्राम डालें", "खेत साफ रखें"])
    out = _answer(monkeypatch, "wording-retry-01")
    assert len(calls) == 2 and any(m["kind"] == "card" for m in out)


def test_unsafe_wording_twice_escalates_without_showing_it(monkeypatch):
    bad = "टेस्टबैनेडफोस डालें"  # the fixture name testbannedphos, in Devanagari
    _compose_with(monkeypatch, [bad, bad])
    out = _answer(monkeypatch, "wording-block-01")
    assert not any(m["kind"] == "card" for m in out)
    assert any("1800-180-1551" in m.get("text", "") for m in out)
    assert not any(bad in m.get("text", "") for m in out)
