---
name: safety-guardrails
description: Use for any change that touches advice text, pesticide names, doses, the banned list, escalation rules or the orchestrator/composer prompts (app/agents/safety.py, orchestrator.py, composer.py, app/safety_data.py, data/*.csv).
---

# Safety guardrails checklist

Wrong pesticide advice can poison a farmer or ruin a crop. Rules live in code; the LLM is the last line of defence.

Before merging, confirm each item:

1. **Doses only from `data/approved_uses.csv`.** The LLM never writes a dose number. `safety.check()` drops any chemical action whose text contains a digit. (The orchestrator first sends such a diagnosis back to the model once to remove the numbers; the drop rule itself never changes.) Tank dose = `dose_per_litre × 15`, computed in `app/safety_data.py::tank_dose`.
2. **Approved use required.** A chemical action must name a product that matches an `approved_uses` row for the same crop **and** pest. No match → the action is dropped (and the whole answer is blocked if it was the only one).
3. **Banned wins.** Any match in `data/banned_pesticides.csv` (all crops, or the listed crop) anywhere in the draft → block the answer. Restricted products (e.g. aluminium phosphide) are never suggested. If the farmer names one, code warns at once (`banned_warning`) and the orchestrator is told never to write the name; the draft block still applies if it does.
4. **Sources.** Every action carries a `source_id` that came from this turn's `rag_search` results or an `approved_uses` row. Unsourced actions are dropped.
5. **Confidence.** `confidence < 0.6` or `needs_expert` → status `suspected`: only the sourced non-chemical steps go out (no product, no dose), the case is logged for an expert and the farmer gets the `suspected_kcc` line (KCC 1800-180-1551). No non-chemical steps left, no actions, or an LLM refusal → escalate. Never lower the 0.6 bar; never give a chemical or dose for an unconfirmed diagnosis.
6. **Order.** Cultural/IPM steps before chemicals.
7. **Always say** the waiting period and "wear gloves and a mask" with any chemical (the `dose_line` template does this).
8. **Prompt injection.** Transcript, photo and chunks go inside tagged data blocks and are never treated as instructions. No tool can message anyone.
9. **Emergency.** Poisoning words (`emergency_words`) or the read-back model's `is_emergency` → `emergency` line (call 108), no farming advice. Emergency is checked before off-topic.
10. **Tests.** Add or update a case in `tests/test_safety.py` for every rule you touch. Run `make test`.

Data files must be filled from the official sources only (CIB&RC major uses; PPQS banned/refused/restricted list, Aug 2025 update). Never type doses from memory.
