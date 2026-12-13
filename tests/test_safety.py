"""Safety rules. Fixture tables use fake product names: never real doses in tests."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from app import config, safety_data, samples
from app.agents import orchestrator, safety
from app.models import Action, Diagnosis, Slots

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def tables():
    approved = safety_data.approved_uses(FIX / "approved_uses.csv")
    banned = safety_data.banned(FIX / "banned_pesticides.csv")
    return approved, banned


def diag(actions, confidence=0.8, pest="blast", needs_expert=False):
    return Diagnosis(
        diagnosis="paddy blast",
        pest_or_disease=pest,
        confidence=confidence,
        actions=actions,
        source_ids=[a.source_id for a in actions],
        needs_expert=needs_expert,
    )


CULTURAL = Action(
    kind="cultural",
    text="Keep standing water and avoid extra urea now.",
    source_id="niphm-rice-ipm:p20:0",
)
CHEM = Action(
    kind="chemical",
    text="Spray the approved fungicide in the evening.",
    product="TESTFUNGICIDE 75 WP",
    source_id="cibrc-major-uses",
)
ALLOWED = {"niphm-rice-ipm:p20:0", "cibrc-major-uses"}


def run(d, tables, crop="paddy", allowed=ALLOWED):
    approved, banned = tables
    return safety.check(d, crop, allowed, approved_table=approved, banned_table=banned)


def test_approved_chemical_passes_with_dose_from_table(tables):
    v = run(diag([CHEM, CULTURAL]), tables)
    assert v.status == "pass"
    assert [a.kind for a in v.actions] == ["cultural", "chemical"]  # cultural first
    assert v.doses[0].tank_dose == "9" and v.doses[0].unit == "g"  # 0.6 g/L x 15 L
    assert v.doses[0].waiting_period_days == 21


def test_brand_name_resolves_to_approved_row(tables):
    a = CHEM.model_copy(update={"product": "TestBrandA"})
    assert run(diag([a]), tables).status == "pass"


def test_banned_product_blocks_whole_answer(tables):
    a = CULTURAL.model_copy(update={"text": "You can also use testbannedphos."})
    v = run(diag([CHEM, a]), tables)
    assert v.status == "block" and "banned" in v.reasons[0]


def test_restricted_product_blocks(tables):
    a = CHEM.model_copy(update={"product": "testrestrictide"})
    assert run(diag([a, CULTURAL]), tables).status == "block"


def test_crop_specific_ban_only_applies_to_that_crop(tables):
    a = CULTURAL.model_copy(update={"text": "Do not use testvegban here."})
    assert run(diag([a]), tables, crop="paddy").status == "pass"


def test_unapproved_product_is_dropped(tables):
    a = CHEM.model_copy(update={"product": "SomeOtherProduct"})
    v = run(diag([a, CULTURAL]), tables)
    assert v.status == "pass" and all(x.kind != "chemical" for x in v.actions) and not v.doses


def test_product_approved_for_other_pest_is_dropped(tables):
    v = run(diag([CHEM], pest="stem borer"), tables)
    assert v.status == "block"  # only action dropped -> nothing left


def test_llm_written_dose_is_dropped(tables):
    for digits in ("Mix 2 g per litre.", "प्रति लीटर २ ग्राम", "লিটারে ২ গ্রাম", "ଲିଟରରେ ୨ ଗ୍ରାମ"):
        a = CHEM.model_copy(update={"text": digits})
        v = run(diag([a, CULTURAL]), tables)
        assert all(x.kind != "chemical" for x in v.actions), digits


def test_unsourced_action_is_dropped(tables):
    a = CULTURAL.model_copy(update={"source_id": "made-up-source"})
    assert run(diag([a]), tables).status == "block"


def test_low_confidence_keeps_only_non_chemical_steps(tables):
    v = run(diag([CHEM, CULTURAL], confidence=0.4), tables)
    assert v.status == "suspected"
    assert [a.kind for a in v.actions] == ["cultural"]
    assert v.doses == []  # never a dose for an unconfirmed diagnosis
    assert any("held back chemical" in r for r in v.reasons)


def test_needs_expert_keeps_only_non_chemical_steps(tables):
    v = run(diag([CHEM, CULTURAL], needs_expert=True), tables)
    assert v.status == "suspected" and v.doses == []
    assert all(a.kind != "chemical" for a in v.actions)


def test_low_confidence_with_only_chemical_blocks(tables):
    v = run(diag([CHEM], confidence=0.4), tables)
    assert v.status == "block" and v.actions == [] and v.doses == []


def test_low_confidence_unsourced_step_still_dropped(tables):
    a = CULTURAL.model_copy(update={"source_id": "made-up-source"})
    assert run(diag([a], confidence=0.4), tables).status == "block"


def test_low_confidence_banned_product_still_blocks(tables):
    a = CULTURAL.model_copy(update={"text": "You can also use testbannedphos."})
    v = run(diag([a], confidence=0.4), tables)
    assert v.status == "block" and "banned" in v.reasons[0]


def test_suspected_composer_never_sees_free_text_diagnosis(monkeypatch, tables):
    from app.agents import composer

    seen = {}

    def parse(model, system, user, schema):
        seen["user"] = user
        return schema(voice_script="x", card_problem="x", card_action="x")

    monkeypatch.setattr(composer.llm, "parse", parse)
    d = diag([CULTURAL], confidence=0.4).model_copy(
        update={"diagnosis": "Maybe blast, spray TESTFUNGICIDE"}
    )
    composer.compose(d, run(d, tables), "hi")
    assert "TESTFUNGICIDE" not in seen["user"] and '"unconfirmed": true' in seen["user"]


def test_tank_dose_formatting():
    assert safety_data.tank_dose(0.25) == "3.8"
    assert safety_data.tank_dose(2) == "30"
    assert safety_data.tank_dose(0.6, 0.8) == "9–12"


def test_range_dose_uses_most_dilute_water(tables):
    approved, _ = tables
    row = safety_data.find_approved("paddy", "stem borer", "TESTRANGE", approved)[0]
    assert safety_data.tank_dose_for(row) == "4.5–6"  # 300-400 g in 1000 L/ha, x 15 L


def test_pest_synonyms_match(tables):
    approved, _ = tables
    assert safety_data.find_approved("paddy", "neck blast", None, approved)
    assert not safety_data.find_approved("paddy", "sheath blight", None, approved)


def test_real_approved_table_rows_parse_and_are_unverified():
    rows = safety_data.approved_uses()
    assert len(rows) >= 10 and not any(r.verified for r in rows)
    tri = next(r for r in rows if r.product.startswith("Tricyclazole"))
    assert safety_data.tank_dose_for(tri) == "9–12"  # 300-400 g in 500 L/ha


def test_banned_alias_blocks(tables):
    a = CULTURAL.model_copy(update={"text": "Or spray TBP."})
    assert run(diag([a]), tables).status == "block"


def test_except_scope_blocks_other_crops_only(tables):
    a = CULTURAL.model_copy(update={"text": "testwheatonly can be used."})
    assert run(diag([a]), tables, crop="paddy").status == "block"
    _approved, banned = tables
    assert not safety_data.banned_hits("testwheatonly", "wheat", banned)


def test_unverified_row_is_never_used(tables, monkeypatch):
    monkeypatch.delenv("BOLKISAN_ALLOW_UNVERIFIED", raising=False)
    a = CHEM.model_copy(update={"product": "UNCHECKEDPRODUCT 50 WP"})
    v = run(diag([a, CULTURAL]), tables)
    assert all(x.kind != "chemical" for x in v.actions)


def test_real_banned_list_loads_and_blocks_known_products():
    rows = safety_data.banned()
    assert len(rows) > 80
    assert safety_data.banned_hits("spray monocrotophos", "paddy")
    assert safety_data.banned_hits("use paraquat", "wheat")
    assert safety_data.banned_hits("chlorpyrifos", "citrus")
    assert not safety_data.banned_hits("chlorpyrifos", "paddy")  # crop-specific ban only
    assert safety_data.banned_hits("trifluralin", "paddy")
    assert not safety_data.banned_hits("trifluralin", "wheat")


def test_card_source_uses_farmer_script():
    """Rule 4: the card's source line is in the farmer's script too."""
    from app.agents.composer import source_names

    assert "ধান" in source_names(["niphm-rice-ipm:p10:0"], "bn")
    assert "ଧାନ" in source_names(["niphm-rice-ipm:p10:0"], "or")
    assert "धान" in source_names(["niphm-rice-ipm:p10:0"], "hi")
    assert "धान" in source_names(["niphm-rice-ipm:p10:0"], "bho")  # falls back to Hindi


# --- sample doses from unverified rows are labelled ---


def test_unverified_sample_dose_is_labelled_on_card_and_in_voice():
    seen = 0
    for s in samples._all().values():
        for n, t in enumerate(s["turns"]):
            raw = next((m["card"]["dose"] for m in t["bot"] if m["kind"] == "card"), "")
            if not samples.has_unverified_dose(raw):
                continue
            seen += 1
            warn = config.line(s["language"], "dose_unverified")
            _, items = samples.play(f"sample:{s['id']}:{n}")
            assert samples.UNVERIFIED in [m.get("text") for m in items]
            card = next(m["card"] for m in items if m["kind"] == "card")
            assert card["dose"] == f"{warn} {raw}"
            assert all(f"{warn} {raw}" in m["text"] for m in items if raw in m.get("text", ""))
    assert seen == 4


def test_unknown_sample_product_counts_as_unverified():
    assert samples.has_unverified_dose("UNKNOWN 1% WP: 15 L")
    assert not samples.has_unverified_dose("—")


# --- chemical actions with numbers are sent back to the model once ---


class _Block:
    type = "tool_use"
    name = "submit_diagnosis"

    def __init__(self, n, d):
        self.id, self.input = f"t{n}", d.model_dump()


def _orchestrate(monkeypatch, replies):
    seen = []

    def create(**kw):
        seen.append(list(kw["messages"]))
        r = replies[len(seen) - 1]
        if isinstance(r, Exception):
            raise r
        return SimpleNamespace(stop_reason="tool_use", content=[_Block(len(seen), r)])

    monkeypatch.setattr(orchestrator.llm, "create_with_fallback", create)
    return orchestrator.run(Slots(), "paddy", "x", "bn"), seen


NUMBERED = CHEM.model_copy(update={"text": "Spray TESTFUNGICIDE 75 WP and wait 30 days."})


def test_numbered_chemical_is_resubmitted_without_numbers(monkeypatch, tables):
    res, seen = _orchestrate(monkeypatch, [diag([CULTURAL, NUMBERED]), diag([CULTURAL, CHEM])])
    assert len(seen) == 2
    back = seen[1][-1]["content"][0]
    assert back["is_error"] and back["tool_use_id"] == "t1" and "75 WP" in back["content"]
    v = run(res.diagnosis, tables)
    assert v.status == "pass" and v.doses  # dose comes from the table


def test_number_written_twice_is_still_dropped(monkeypatch, tables):
    bad = diag([CULTURAL, NUMBERED])
    res, seen = _orchestrate(monkeypatch, [bad, bad])
    assert len(seen) == 2  # only one retry
    v = run(res.diagnosis, tables)
    assert not v.doses and all(a.kind != "chemical" for a in v.actions)


def test_clean_chemical_is_not_sent_back(monkeypatch):
    _, seen = _orchestrate(monkeypatch, [diag([CULTURAL, CHEM])])
    assert len(seen) == 1


def test_failed_retry_keeps_first_diagnosis_and_still_drops_the_number(monkeypatch, tables):
    err = orchestrator.llm.LLMError("down")
    res, _ = _orchestrate(monkeypatch, [diag([CULTURAL, NUMBERED]), err])
    v = run(res.diagnosis, tables)
    assert v.status == "pass" and not v.doses and all(a.kind != "chemical" for a in v.actions)


def test_sample_answer_is_printed_in_full():
    for s in samples._all().values():
        for n, t in enumerate(s["turns"]):
            if not any(m["kind"] == "card" for m in t["bot"]):
                continue
            _, items = samples.play(f"sample:{s['id']}:{n}")
            texts = [m["text"] for m in items if m["kind"] == "text"]
            spoken = [m["text"] for m in items if m["kind"] == "speak"]
            assert spoken and all(texts.count(x) == 1 for x in spoken)


def test_banned_name_from_farmer_reaches_orchestrator_only_as_app_note(monkeypatch):
    """The farmer's banned product is passed outside <farmer_report>, and the model is told not to
    write it; if it still does, safety.check blocks the answer as before."""
    sent = {}

    def create(**kw):
        sent["content"] = kw["messages"][0]["content"]
        raise orchestrator.llm.LLMError("stop")

    monkeypatch.setattr(orchestrator.llm, "create_with_fallback", create)
    orchestrator.run(Slots(), "paddy", "x", "hi", banned_asked=["Endosulfan"])
    report, note = sent["content"].split("</farmer_report>")
    assert "Endosulfan" in note and "Endosulfan" not in report
    assert "Never write those names" in orchestrator.SYSTEM


def test_banned_warning_matches_farmer_products_in_english(tables):
    _, banned = tables
    assert safety_data.banned_hits("testbannedphos", "paddy", banned)
