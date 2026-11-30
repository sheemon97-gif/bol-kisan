"""Safety checker: plain code, runs on every diagnosis before anything reaches the farmer.

Rules are listed in .claude/skills/safety-guardrails/SKILL.md.
"""

from __future__ import annotations

import re

from app import phonetics, safety_data
from app.models import Composed, Diagnosis, DoseInfo, SafetyVerdict

CONFIDENCE_THRESHOLD = 0.6
DIGIT = re.compile(r"[0-9०-९০-৯୦-୯]")  # ASCII, Devanagari, Bengali, Odia digits
ORDER = {"cultural": 0, "ipm": 1, "monitor": 2, "chemical": 3}


def check(
    diag: Diagnosis, crop: str, allowed_source_ids: set[str], approved_table=None, banned_table=None
) -> SafetyVerdict:
    reasons: list[str] = []

    if diag.needs_expert:
        reasons.append("orchestrator asked for an expert")
    if diag.confidence < CONFIDENCE_THRESHOLD:
        reasons.append(f"confidence {diag.confidence:.2f} < {CONFIDENCE_THRESHOLD}")

    full_text = " ".join(
        [
            diag.diagnosis,
            *(a.text for a in diag.actions),
            *((a.product or "") for a in diag.actions),
        ]
    )
    hits = safety_data.banned_hits(full_text, crop, banned_table)
    if hits:
        return SafetyVerdict(
            status="block",
            reasons=[f"banned/restricted product: {h.name} ({h.status})" for h in hits],
        )

    kept, doses = [], []
    for a in diag.actions:
        if a.source_id not in allowed_source_ids:
            reasons.append(f"dropped unsourced action: {a.text[:60]}")
            continue
        if a.kind == "chemical":
            if DIGIT.search(a.text):
                reasons.append(
                    f"dropped chemical action with a number written by the LLM: {a.text[:60]}"
                )
                continue
            rows = safety_data.find_approved(
                crop, diag.pest_or_disease or "", a.product, approved_table
            )
            if not a.product or not rows:
                reasons.append(
                    f"dropped unapproved product for {crop}/{diag.pest_or_disease}: {a.product}"
                )
                continue
            row = rows[0]
            doses.append(
                DoseInfo(
                    product=row.product,
                    tank_dose=safety_data.tank_dose_for(row),
                    unit=row.dose_unit,
                    waiting_period_days=row.waiting_period_days,
                    source_id=row.source_id,
                )
            )
        kept.append(a)

    if not kept:
        reasons.append("no actions left after checks")
    blocking = diag.needs_expert or diag.confidence < CONFIDENCE_THRESHOLD or not kept
    kept.sort(key=lambda a: ORDER[a.kind])
    return SafetyVerdict(
        status="block" if blocking else "pass",
        reasons=reasons,
        actions=[] if blocking else kept,
        doses=[] if blocking else doses,
    )


# Quantities spelled without digits. "gram" also means "village" in Bengali and Hindi, so it
# only counts after a number word; the other units have no everyday second meaning here.
_NUM = (
    "एक|दो|तीन|चार|पाँच|पांच|छह|सात|आठ|नौ|दस|बीस|सौ|आधा|"
    "এক|দুই|তিন|চার|পাঁচ|ছয়|সাত|আট|নয়|দশ|কুড়ি|একশো|আধা|"
    "ଏକ|ଦୁଇ|ତିନି|ଚାରି|ପାଞ୍ଚ|ଛଅ|ସାତ|ଆଠ|ନଅ|ଦଶ|କୋଡ଼ିଏ|ଶହେ|ଅଧା|"
    "one|two|three|four|five|six|seven|eight|nine|ten|twenty|hundred|half"
)
_GRAM = "ग्राम|গ্রাম|ଗ୍ରାମ|grams?"
_UNIT = (
    "मिली|मिलीलीटर|लीटर|लिटर|किलो|किलोग्राम|प्रतिशत|মিলি|মিলিলিটার|লিটার|কেজি|কিলো|শতাংশ|"
    "ମିଲି|ମିଲିଲିଟର|ଲିଟର|କିଲୋ|କେଜି|ପ୍ରତିଶତ|ml|millilit(?:re|er)s?|lit(?:re|er)s?|kg|percent"
)
_EDGE_L, _EDGE_R = r"(?<![a-z\u0900-\u0dff])", r"(?![a-z\u0900-\u0dff])"
QUANTITY = re.compile(rf"%|{_EDGE_L}(?:(?:{_NUM})\s+(?:{_GRAM})|{_UNIT}){_EDGE_R}", re.IGNORECASE)


def check_wording(
    composed: Composed, verdict: SafetyVerdict, crop: str, approved_table=None, banned_table=None
) -> list[str]:
    """Second gate: the composer's own words, after it rewrote the checked diagnosis.

    Code adds the dose and source lines later, so the composer's text must hold no number, no
    quantity, no banned product and no product the safety check did not approve.
    """
    text = f"{composed.voice_script} {composed.card_problem} {composed.card_action}"
    reasons = []
    if DIGIT.search(text):
        reasons.append("composer wrote a number")
    if QUANTITY.search(text):
        reasons.append("composer wrote a quantity")

    hits = {h.name for h in safety_data.banned_hits(text, crop, banned_table)}
    banned = safety_data.banned() if banned_table is None else banned_table
    hits |= {
        b.name
        for b in banned
        if b.applies_to(crop) and any(phonetics.mentions(text, n) for n in b.names())
    }
    reasons += [f"composer named a banned/restricted product: {h}" for h in sorted(hits)]

    approved = safety_data.approved_uses() if approved_table is None else approved_table
    doses = {safety_data.norm(d.product) for d in verdict.doses}
    allowed = {
        n for u in approved if safety_data.norm(u.product) in doses for n in u.ingredient_names()
    }
    others = {n for u in approved for n in u.ingredient_names()} - allowed
    padded = f" {safety_data.norm(text)} "
    reasons += [
        f"composer named a product that was not approved here: {n}"
        for n in sorted(others)
        if f" {n} " in padded or phonetics.mentions(text, n)
    ]
    return reasons
