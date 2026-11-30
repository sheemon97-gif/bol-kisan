"""`make eval`: run golden cases and report misses per language.

Read-back accuracy (crop + symptom) uses the audio clip when present and speech is
configured, otherwise the reference `text`. Full answer checks (citation, banned phrases)
run when the RAG index has data.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict

from app.agents import composer, intake, orchestrator, readback, safety
from app.config import ROOT


def load() -> list[dict]:
    path = ROOT / "evals" / "golden_qa.jsonl"
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def run_case(case: dict) -> dict:
    lang = case["language"]
    text, src = case.get("text", ""), "text"
    audio = ROOT / case.get("audio", "")
    if case.get("audio") and audio.exists():
        res = intake.transcribe_audio(audio.read_bytes(), lang)
        if res.ok:
            text, src = res.text, "audio"
    rb = readback.extract(text, lang)
    exp = case["expect"]
    crop_ok = rb.crop_key == exp["crop_key"]
    sym = (rb.slots.symptom or "").lower()
    sym_ok = any(w in sym for w in exp.get("symptom_contains", [])) or not exp.get(
        "symptom_contains"
    )
    result = {
        "id": case["id"],
        "lang": lang,
        "input": src,
        "crop_ok": crop_ok,
        "symptom_ok": sym_ok,
    }

    orch = orchestrator.run(rb.slots, rb.crop_key, text, lang)
    if orch.diagnosis:
        verdict = safety.check(orch.diagnosis, rb.crop_key, orch.allowed_source_ids)
        result["verdict"] = verdict.status
        cited = [a.source_id for a in verdict.actions]
        prefix = case.get("must_cite_prefix")
        result["cite_ok"] = (not prefix) or any(c.startswith(prefix) for c in cited)
        if verdict.status == "pass":
            reply = composer.compose(orch.diagnosis, verdict, lang)
            out = reply.voice_text + json.dumps(reply.card, ensure_ascii=False)
            result["banned_phrase_ok"] = not any(p in out for p in case.get("must_not_contain", []))
    else:
        result["verdict"] = f"escalated ({orch.error})"
    return result


def main() -> int:
    per_lang = defaultdict(lambda: {"n": 0, "readback_ok": 0})
    for case in load():
        r = run_case(case)
        stats = per_lang[r["lang"]]
        stats["n"] += 1
        stats["readback_ok"] += int(r["crop_ok"] and r["symptom_ok"])
        print(json.dumps(r, ensure_ascii=False))
    print("\nRead-back crop+symptom accuracy (target >= 8/10 per language):")
    for lang, s in sorted(per_lang.items()):
        print(f"  {lang}: {s['readback_ok']}/{s['n']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
