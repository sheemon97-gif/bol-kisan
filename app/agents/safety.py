"""Safety checker: plain code, runs on every diagnosis before anything reaches the farmer.

Rules are listed in .claude/skills/safety-guardrails/SKILL.md.
"""

from __future__ import annotations

import re

from app import safety_data
from app.models import Diagnosis, DoseInfo, SafetyVerdict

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

    kept.sort(key=lambda a: ORDER[a.kind])
    unsure = diag.needs_expert or diag.confidence < CONFIDENCE_THRESHOLD
    if unsure:
        # Unconfirmed diagnosis: never a chemical or a dose. Sourced non-chemical steps
        # still go out, marked "suspected", and the farmer is sent to KCC for the rest.
        safe = [a for a in kept if a.kind != "chemical"]
        if len(safe) < len(kept):
            reasons.append("held back chemical advice: diagnosis not confirmed")
        if not safe:
            reasons.append("no non-chemical actions left after checks")
            return SafetyVerdict(status="block", reasons=reasons)
        return SafetyVerdict(status="suspected", reasons=reasons, actions=safe)
    if not kept:
        reasons.append("no actions left after checks")
        return SafetyVerdict(status="block", reasons=reasons)
    return SafetyVerdict(status="pass", reasons=reasons, actions=kept, doses=doses)
