"""Composer: approved actions -> voice script + card lines in the farmer's language.

Dose and source lines are built by code (never by the LLM) and appended here.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from app import config, llm
from app.agents import safety
from app.models import Composed, Diagnosis, SafetyVerdict

log = logging.getLogger(__name__)

SYSTEM = """You write the spoken reply of a crop advisory bot in {language_name}, {script} script.
Style: short sentences, respectful ({address}), like a friendly village extension worker.
Use the farmer's own words for inputs (urea, DAP). Keep the voice script to about 100-130 words.

Input is approved JSON. You may reword, but you must not add any fact, product, dose, number of
days or quantity that is not in it. Do NOT mention any dose or quantity at all; the app appends
the dose line itself.

Return:
- voice_script: problem in one sentence, then the actions in order.
- card_problem: the problem in under 10 words.
- card_action: the non-chemical actions in under 20 words.
{examples}"""

ADDRESS = {"bho": "रउआ / राउर", "bn": "আপনি", "hi": "आप", "or": "ଆପଣ"}


@dataclass
class Reply:
    voice_text: str
    card: dict


def _examples(lang: str) -> str:
    name = config.GLOSSARY_COLUMN[lang]
    path = config.ROOT / ".claude/skills/regional-response-style/examples" / f"{name}.md"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    return "" if "TODO" in text else f"\nExamples:\n{text}"


def dose_lines(verdict: SafetyVerdict, lang: str) -> list[str]:
    return [
        config.line(
            lang,
            "dose_line",
            product=d.product,
            tank_dose=d.tank_dose,
            unit=config.label(lang, f"unit_{d.unit}"),
            days=d.waiting_period_days,
        )
        for d in verdict.doses
    ]


def source_names(source_ids: list[str], lang: str = "hi") -> str:
    from app.rag.sources import short_name

    names = []
    for sid in source_ids:
        n = short_name(sid, lang)
        if n not in names:
            names.append(n)
    return ", ".join(names)


class UnsafeWording(Exception):
    """The composer's text failed the second safety check twice. The pipeline escalates."""


def compose(diag: Diagnosis, verdict: SafetyVerdict, lang: str, crop: str) -> Reply:
    cfg = config.lang_cfg(lang)
    payload = {
        "diagnosis": diag.diagnosis,
        "actions": [
            {"kind": a.kind, "text": a.text, "product": a.product} for a in verdict.actions
        ],
    }
    reasons: list[str] = []
    for _ in range(2):  # one retry, then escalate
        composed = llm.parse(
            llm.HAIKU,
            SYSTEM.format(
                language_name=cfg["name"],
                script=cfg["script"].capitalize(),
                address=ADDRESS[lang],
                examples=_examples(lang),
            ),
            f"<approved>\n{json.dumps(payload, ensure_ascii=False)}\n</approved>",
            Composed,
        )
        reasons = safety.check_wording(composed, verdict, crop)
        if not reasons:
            break
        log.warning("composer wording rejected: %s", "; ".join(reasons))
    else:
        raise UnsafeWording("; ".join(reasons))
    doses = dose_lines(verdict, lang)
    sids = [a.source_id for a in verdict.actions] + [d.source_id for d in verdict.doses]
    sources = source_names(sids, lang)
    voice = " ".join([composed.voice_script, *doses])
    card = {
        "problem": composed.card_problem,
        "todo": composed.card_action,
        "dose": " ".join(doses) if doses else "—",
        "source": sources,
        "labels": {k: config.label(lang, k) for k in ("problem", "todo", "dose", "source")},
    }
    return Reply(voice_text=voice, card=card)
