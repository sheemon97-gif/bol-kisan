# Safety: POC v0.1

The checklist for contributors is `.claude/skills/safety-guardrails/SKILL.md`. The code is in `app/agents/safety.py` and `app/safety_data.py`; the tests are in `tests/test_safety.py`.

| Risk | Guardrail | Where |
|---|---|---|
| Banned or restricted product | Name/ingredient match against `banned_pesticides.csv` anywhere in the draft → block | `safety.check` |
| Farmer names a banned product | Read-back lists products in English; code matches them against `banned_pesticides.csv` → `banned_warning` line at once, then the diagnosis runs with an app note never to write that name (the block above still applies) | `pipeline`, `readback`, `orchestrator` |
| Unapproved product | Chemical action needs an `approved_uses` row for crop × pest → else dropped | `safety.check` |
| Wrong dose | LLM never writes numbers in chemical actions; dose = row × 15 L, by code | `safety_data.tank_dose`, `dose_line` template |
| Unsure diagnosis | confidence < 0.6 or `needs_expert` → sourced non-chemical steps only, marked suspected, plus KCC line and expert case; no actions or refusal → escalate | `safety.check`, `orchestrator`, `pipeline` |
| Made-up facts | Every action needs a `source_id` from this turn's tool results | `safety.check` |
| Prompt injection | Farmer input wrapped in `<farmer_report>` / `<retrieved>` tags, declared as data | prompts |
| Emergency | Emergency word list (code), then `is_emergency` from the read-back model as a second net → 108 line, no advice | `intake`, `readback`, `pipeline` |
| Off-topic | `is_farming=false` → polite redirect; checked on new questions, follow-up details and slot corrections, so off-topic text never reaches the diagnosis | `readback`, `pipeline` |

## Privacy (DPDP, followed early)
- Consent before anything is stored. Only language, crop facts and a hashed session/phone ID are kept.
- "मेरा डेटा हटाओ" / "আমার ডেটা মুছে দাও" deletes the session and its audit rows.
- Audio is not stored in the POC (processed in memory). v1: object storage with a 30-day delete.
