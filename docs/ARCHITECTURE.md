# Architecture: POC v0.1

```
Browser simulator (static/index.html)
   │  POST /sim/message  (multipart: session_id, kind=text|audio|image|choice, text?, file?)
   ▼
FastAPI (app/main.py) ──► pipeline.handle()  (app/pipeline.py, step machine, channel-agnostic)
                              │
      ┌───────────────────────┼──────────────────────────────────────────┐
      ▼                       ▼                                          ▼
 speech/convert (ffmpeg)   agents/readback (Haiku)              agents/vision (Sonnet)
 speech/asr (Wispr Flow)        │                                        │
                                ▼                                        ▼
                     agents/orchestrator (Sonnet + tools: rag_search, check_pesticide, submit_diagnosis)
                                │
                                ▼
                     agents/safety (pure code)  ── block ──► agents/escalation
                                │ pass
                                ▼
                     agents/composer (Haiku) + code-built dose/source lines
                                │
                                ▼
                     speech/tts (router) ──► JSON reply: text / speak (browser voice) / audio / card / choices
```

The POC runs synchronously inside the request (no queue). WhatsApp in v1 adds `/webhook` → Redis queue → worker that calls the same `pipeline.handle()`.

## Session steps
`choose_language → [consent, off by default] → awaiting_problem → confirming ⇄ fixing → photo_offer → (diagnose) → feedback → [adding_context → (diagnose)] → done`

Without `ANTHROPIC_API_KEY`, the language pick and any problem offer recorded samples (`app/samples.py`, `data/samples.json`). Each `sample:<id>:<turn>` button replays the next recorded turn; replies are labelled "Recorded sample (key not set)". Samples are recorded from the live pipeline with `python -m scripts.record_samples`.

Sessions are in memory (`app/store.py`) for the POC. Audit and escalations go to Postgres when `DATABASE_URL` is set, otherwise to `var/*.jsonl`.

## Agent contracts (Pydantic, `app/models.py`)
- Readback: `ReadbackResult{is_farming, crop_key, slots: Slots, readback}`
- Vision: `VisionResult{crop, plant_part, visible_signs[], image_quality}`
- Orchestrator: `Diagnosis{diagnosis, pest_or_disease, confidence, actions[Action{kind, text, product, source_id}], source_ids[], needs_expert}`
- Safety: `SafetyVerdict{status: pass|block, reasons[], actions[], doses[DoseInfo]}`
- Composer: `Composed{voice_script, card_problem, card_action}`. `safety.check_wording` (code) then rejects any number, quantity, banned product or unapproved product in that text, including names spelled in Indic script (`app/phonetics.py`): one retry, then escalation

## Models
- `claude-sonnet-5-5`: orchestrator (with server-side refusal fallback) and vision
- `claude-haiku-5-5`: read-back and composer

## RAG
- `chunks` table: text + English gloss, `tsvector` + BGE-M3 `vector(1024)`.
- Search: filter crop → state; keyword + vector; reciprocal rank fusion; top 4.
- Doses and bans are **not** in RAG: CSV tables loaded by `app/safety_data.py`.
