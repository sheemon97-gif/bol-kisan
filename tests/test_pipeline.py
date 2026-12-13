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
    def run(slots, crop_key, transcript, lang, vision=None, banned_asked=None):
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
    assert speak["text"] in [m["text"] for m in final if m["kind"] == "text"]  # printed in full


def test_low_confidence_sends_safe_steps_no_chemical_and_kcc(monkeypatch, tmp_path):
    monkeypatch.setattr(orchestrator, "run", _orch(GOOD.model_copy(update={"confidence": 0.3})))
    sid = "test-escalate-01"
    final = talk(
        sid,
        ("choice", "lang:bn"),
        ("text", "ধানের পাতায় দাগ"),
        ("choice", "yes"),
        ("choice", "photo:skip"),
    )
    card = next(m["card"] for m in final if m["kind"] == "card")
    assert card["dose"] == "—"  # no chemical, no dose for an unconfirmed diagnosis
    texts = [m["text"] for m in final if m["kind"] == "text"]
    assert config.line("bn", "suspected_kcc") in texts
    assert not any("TESTFUNGICIDE" in t or "গ্রাম" in t for t in texts)
    assert "suspected" in (tmp_path / "escalations.jsonl").read_text()  # case goes to an expert


def test_low_confidence_with_only_chemical_escalates_with_kcc(monkeypatch):
    only_chem = GOOD.model_copy(update={"confidence": 0.3, "actions": GOOD.actions[1:]})
    monkeypatch.setattr(orchestrator, "run", _orch(only_chem))
    final = talk(
        "test-escalate-02",
        ("choice", "lang:hi"),
        ("text", "धान में धब्बे"),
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
    assert talk(sid, ("text", "mujhe loan chahiye"))[0]["text"] == config.line("hi", "off_topic")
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


def test_page_plays_one_voice_at_a_time():
    """Every voice goes through one queue, so the answer and the next question never overlap."""
    page = (Path(__file__).parents[1] / "static" / "index.html").read_text(encoding="utf-8")
    assert "function stopVoices" in page and "enqueue(job)" in page
    assert page.count("synth.speak(") == 1  # only inside the queue job
    assert page.count("synth.cancel()") == 1


def test_readback_prompt_corrects_misheard_words_but_adds_no_signs():
    system = readback._system("hi")
    assert "आँख जैसे धब्बे" in system and "never add a sign" in system


def test_off_topic_follow_up_is_not_added_to_the_case(monkeypatch):
    sid = "test-feedback-03"
    _, calls = _answered(monkeypatch, sid)
    out = talk(sid, ("text", "who won the cricket loan match"))  # "loan" -> not farming in stub
    assert out[0]["text"] == config.line("hi", "off_topic")
    assert len(calls) == 1  # no second diagnosis
    out = talk(sid, ("text", "पौधे 40 दिन के हैं"))  # real details still work afterwards
    assert len(calls) == 2 and "cricket" not in calls[1][2]


def test_follow_up_about_another_crop_starts_a_new_case(monkeypatch):
    sid = "test-feedback-04"
    _, calls = _answered(monkeypatch, sid)
    monkeypatch.setattr(
        readback,
        "extract",
        lambda text, lang, **kw: ReadbackResult(
            is_farming=True,
            crop_key="wheat",
            slots=Slots(crop="wheat", symptom="yellow stripes"),
            readback="आप कह रहे हैं कि गेहूँ में पीली धारियाँ हैं।",
        ),
    )
    out = talk(sid, ("text", "गेहूँ में भी पीली धारियाँ हैं"))
    assert "गेहूँ" in out[0]["text"] and len(calls) == 1  # read back first, no paddy re-diagnosis
    assert store.sessions.get(sid).crop_key == "wheat"


def test_off_topic_slot_correction_is_refused(monkeypatch):
    sid = "test-fixing-0001"
    talk(sid, ("choice", "lang:hi"), ("text", "धान में धब्बे"), ("choice", "no"))
    talk(sid, ("choice", "slot:symptom"))
    out = talk(sid, ("text", "loan kab milega"))
    assert out[0]["text"] == config.line("hi", "off_topic")
    assert store.sessions.get(sid).slots.symptom == "spindle-shaped spots on leaves"


def test_model_flagged_poisoning_gets_108_not_off_topic(monkeypatch):
    monkeypatch.setattr(
        readback,
        "extract",
        lambda text, lang, **kw: ReadbackResult(
            is_emergency=True, is_farming=False, crop_key="unknown", slots=Slots(), readback="-"
        ),
    )
    out = talk("test-emerg-llm01", ("choice", "lang:hi"), ("text", "भाई ने गलती से दवाई पी ली"))
    assert out[0]["text"] == config.line("hi", "emergency")


def _stub_readback(monkeypatch, **kw):
    base = {
        "is_farming": True,
        "crop_key": "paddy",
        "slots": Slots(crop="paddy", symptom="stem borer"),
        "readback": "आप कह रहे हैं कि धान में तना छेदक है।",
    }
    base.update(kw)
    monkeypatch.setattr(readback, "extract", lambda text, lang, **k: ReadbackResult(**base))


def test_vague_problem_asks_crop_and_signs_once_then_combines(monkeypatch):
    seen = []

    def extract(text, lang, **kw):
        seen.append(text)
        vague = len(seen) == 1
        return ReadbackResult(
            is_farming=True,
            crop_key="unknown" if vague else "paddy",
            slots=Slots(
                symptom=None if vague else "yellow leaves", crop=None if vague else "paddy"
            ),
            readback="आप कह रहे हैं कि धान के पत्ते पीले हैं।",
        )

    monkeypatch.setattr(readback, "extract", extract)
    sid = "test-vague-00001"
    out = talk(sid, ("choice", "lang:hi"), ("text", "मेरी फसल खराब हो रही है"))
    assert out[0]["text"] == config.line("hi", "ask_details")
    out = talk(sid, ("text", "धान में पत्ते पीले हैं"))
    assert "सही है?" in out[0]["text"]  # now read back
    assert seen[1] == "मेरी फसल खराब हो रही है\nधान में पत्ते पीले हैं"  # both messages used


def test_still_vague_after_asking_once_does_not_loop(monkeypatch):
    _stub_readback(monkeypatch, crop_key="unknown", slots=Slots())
    sid = "test-vague-00002"
    talk(sid, ("choice", "lang:hi"), ("text", "फसल खराब है"))
    out = talk(sid, ("text", "पता नहीं"))
    assert out[0]["text"] != config.line("hi", "ask_details")


def test_other_crop_says_paddy_and_wheat_only_with_kcc(monkeypatch, tmp_path):
    _stub_readback(monkeypatch, crop_key="other", slots=Slots(crop="tomato", symptom="curling"))
    out = talk("test-tomato-0001", ("choice", "lang:hi"), ("text", "टमाटर के पत्ते मुड़ रहे हैं"))
    assert out[0]["text"] == config.line("hi", "crop_not_covered")
    assert "1800-180-1551" in out[0]["text"]
    assert "crop out of scope: tomato" in (tmp_path / "escalations.jsonl").read_text()


def test_banned_product_named_by_farmer_is_warned_then_approved_advice(monkeypatch):
    _stub_readback(monkeypatch, products=["testbannedphos"])
    seen = {}

    def run(slots, crop_key, transcript, lang, vision=None, banned_asked=None):
        seen["banned"] = banned_asked
        return _orch(GOOD)(slots, crop_key, transcript, lang, vision)

    monkeypatch.setattr(orchestrator, "run", run)
    sid = "test-banned-0001"
    out = talk(sid, ("choice", "lang:hi"), ("text", "धान में तना छेदक है, वो बैन वाली दवा डालूँ?"))
    assert out[0]["text"] == config.line("hi", "banned_warning", product="testbannedphos")
    texts = [m["text"] for m in out if m["kind"] == "text"]
    assert "सही है?" in texts[1]  # still read back and answered
    final = talk(sid, ("choice", "yes"), ("choice", "photo:skip"))
    assert seen["banned"] == ["testbannedphos"]
    assert any(m["kind"] == "card" for m in final)


def test_named_crop_without_symptom_is_read_back_not_asked(monkeypatch):
    _stub_readback(monkeypatch, slots=Slots(crop="paddy", symptom=None))
    out = talk("test-vague-00003", ("choice", "lang:hi"), ("text", "धान में फुदके हैं, नुकसान नहीं"))
    assert out[0]["text"] != config.line("hi", "ask_details")
    assert "सही है?" in out[0]["text"]
