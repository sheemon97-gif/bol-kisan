# Bol Kisan POC (v0.1): requirements, stack and essentials

## Context
The Activity 2 plan describes the full product: 4 languages + Hindi, 5 crops, WhatsApp, Redis queue, 8 agents, day-3 follow-up, KVK queue, DPDP flows. The POC is meant for a **demo**, so it should be one complete, reliable path through that design: **voice in → read-back → (photo) → cited diagnosis → voice + text card out**. It should keep the parts judges will look for (dialect speech, read-back, citations, the banned-product block) and drop or stub everything else. The project folder `Bol Kisan/` is empty, so this is a greenfield build.

## 1. POC scope (what's in, what's cut)

| Area | POC v0.1 | Deferred to v1 |
|---|---|---|
| Channel | **Web simulator only** (one HTML page: mic, photo upload, audio player, text card). `app/pipeline.py` stays channel-agnostic so WhatsApp can be added in v1 | WhatsApp Cloud API, templates, the 24-hour window, follow-ups |
| Languages | **Hindi + Bengali**, both on Wispr Flow speech-to-text (updated 28 Nov 2026: BHASHINI dropped) | Bhojpuri, Maithili, Odia (lines for Bhojpuri are already drafted) |
| Crops | **Paddy + wheat**, about 5 problems each (e.g. paddy: blast, BPH, stem borer, BLB, sheath blight; wheat: rust, aphid, termite, loose smut, leaf blight) | Potato, mustard, brinjal |
| Agents | Intake → read-back → vision (optional) → orchestrator → safety (code) → composer | Day-3 follow-up, KVK admin page (POC only logs escalations to a table and shows the KCC number) |
| Infra | FastAPI + `BackgroundTasks` (no Redis), Postgres + pgvector in Docker | Redis/RQ, dead-letter queue, scheduler, object storage |
| Privacy | Language pick + one consent line, a delete command, phone stored hashed | Full DPDP retention jobs |

## 2. Functional requirements (demo acceptance)
1. The farmer picks a language. The consent line plays and the farmer says "haan" or taps yes.
2. The farmer records a voice note of 1 s to 3 min. The ASR adapter (routed by `config/languages.yaml`) returns `{text, language, confidence}`.
3. Confidence < 0.6 → clean with an ffmpeg `afftdn` filter and retry once → otherwise the "please re-record" line.
4. Haiku extracts slots `{crop, plant_part, symptom, since_when, already_sprayed}` and composes a read-back in the farmer's language. If the farmer says no, only that slot is re-asked. After 2 misses → ask for a photo or escalate.
5. Optional photo → Sonnet vision → `{visible_signs, image_quality}` (used as evidence only).
6. The Sonnet orchestrator, with tools `rag_search` and `check_pesticide`, returns JSON `{diagnosis, confidence, actions[{text, source_id}], source_ids[]}`, validated with Pydantic.
7. The **safety checker in code** blocks any product that is not in `approved_uses` for that crop × pest or is in `banned`. The dose is copied from the row and converted to "per 15-litre tank" in code. Low confidence or no source → escalation message + KCC 1800-180-1551.
8. The Haiku composer writes a voice script of about 60 s plus a 4-line card (problem / what to do / dose per tank + waiting period / source) in the farmer's script → TTS → playable audio. If TTS fails, the text card is shown alone.
9. An audit row is stored for every answer (transcript, sources, model IDs, verdict).

**Demo targets:** 10 clips per POC language; the read-back gets crop + symptom right in ≥ 8/10; 100% of product mentions are cited; 0 banned products; end-to-end time ≤ 60 s.

## 3. Stack

| Layer | Choice |
|---|---|
| Language/runtime | Python 3.12, `uv` for dependencies |
| API | FastAPI + Uvicorn; `POST /sim/message`, `POST /sim/confirm`, `GET /` serves the simulator |
| Frontend | A single `static/index.html` with vanilla JS and the MediaRecorder API (webm/opus) |
| Audio | ffmpeg (input → 16 kHz mono wav; TTS wav → mp3/ogg for the browser) |
| ASR | Wispr Flow REST API (`POST https://platform-api.wisprflow.ai/api/v1/dash/api`, base64 16 kHz wav, `language: ["hi"]` or `["bn"]`) |
| TTS | Browser built-in voice (Web Speech API, hi-IN / bn-IN) for the demo; optional self-hosted IISc SYSPIN via `SYSPIN_TTS_URL` |
| LLM | Anthropic API: `claude-sonnet-5-5` (orchestrator, vision), `claude-haiku-5-5` (intake clean-up, read-back, composer) |
| RAG | Postgres 16 + pgvector + `tsvector` full-text; BGE-M3 embeddings (sentence-transformers, local); RRF merge, top 4 |
| Ingestion | pdfplumber + Tesseract (hin, ben, eng) for scanned pages |
| Data | SQL tables: `approved_uses`, `banned`, `sessions`, `answers`, `audit`, `escalations` |
| Dev/hosting | Docker Compose (api + postgres + tts) locally; Render/Railway + Neon (India region) for the demo URL (HTTPS is needed for the browser mic) |
| Testing | pytest + `make eval` (golden JSONL + audio clips) |

## 4. Repo layout to create
```
CLAUDE.md                     # brief, commands, hard rules
docs/PRD.md  ARCHITECTURE.md  SAFETY.md   # pasted from the Activity 2 plan
config/languages.yaml         # hi, bn → asr/tts provider, voice, script
app/main.py                   # FastAPI routes
app/pipeline.py               # process(message) – shared by the sim and the webhook
app/speech/asr.py  tts.py  convert.py     # adapters: wispr (ASR), browser / syspin (TTS)
app/agents/intake.py readback.py vision.py orchestrator.py safety.py composer.py escalation.py
app/rag/ingest.py  search.py
app/db.py  models.py (Pydantic contracts)
assets/prompts/<lang>/        # recorded greeting + consent (optional)
data/sources.yaml approved_uses.csv banned_pesticides.csv
glossary/agri_terms.csv       # bho, mai, bn, or, hi, en, type
evals/golden_qa.jsonl  evals/audio/<lang>/
static/index.html
.claude/settings.json  .claude/skills/{indic-voice-pipeline,safety-guardrails,regional-response-style}/SKILL.md
.env.example  docker-compose.yml  Makefile (dev, test, ingest, eval)
```
(The skills for WhatsApp and RAG ingestion and the 3 dev subagents can be added after the POC.)

## 5. Essentials to arrange before coding (the critical path)
**Accounts and keys** (put in `.env`, never committed):
- `ANTHROPIC_API_KEY`
- `WISPR_API_KEY`: Wispr Flow API is exclusive access, so the org must be approved first (enterprise@wisprflow.ai), then create a key at platform.wisprflow.ai. **Do this first.**
- Neon/Supabase Postgres `DATABASE_URL` (or the local Docker Postgres)
- No Meta or ngrok setup needed for the POC

**Data (hand-curated for 2 crops):**
- PoP PDFs: BAU Sabour/RPCAU (paddy, wheat, Bihar) and BCKV (paddy, wheat, WB) → `data/sources.yaml`
- `approved_uses.csv`: about 20–30 CIB&RC rows (crop, pest, product, dose, dilution, waiting period)
- `banned_pesticides.csv`: the PPQS Aug 2025 list, including restricted products (e.g. aluminium phosphide) and crop-specific bans
- Glossary of about 100 rows (crop, pest, symptom and unit words in bho/bn/hi plus English)

**People:**
- One native speaker each for Hindi and Bengali: record 10 test clips each, review the read-back frames and sample replies, and optionally record the greeting and consent lines
- One person to check the agronomy content (a KVK contact if possible)

**Machine:** ffmpeg, Tesseract with hin and ben language packs, Docker, about 8 GB RAM for BGE-M3 and SYSPIN on CPU.

**Licence check:** confirm the Wispr Flow terms allow a public demo.

## 6. Build order (about 10 working days)
1. **Day 1:** scaffold the repo, `CLAUDE.md` and docs; get keys; run the 20 clips through Wispr Flow for hi and bn.
2. **Days 2–3:** speech adapters + ffmpeg + simulator page → round trip from voice to transcript to TTS echo working.
3. **Days 3–4:** data CSVs + ingestion + `rag_search` / `check_pesticide`; retrieval eval on 15 golden questions.
4. **Days 5–6:** agents (intake, read-back loop, orchestrator, safety, composer), with JSON contracts and pytest for the safety rules.
5. **Day 7:** vision, escalation, consent/delete, audit log.
6. **Day 8:** `make eval` on all clips; tune glossary hints and prompts; native-speaker review.
7. **Days 9–10:** hosted deploy and the demo script (Hindi paddy-blast case, Bengali case, one banned-product refusal, one noisy-clip re-record), plus a backup screen recording of the demo.

## Verification
- `make test`: unit tests for the dose conversion, the banned and unapproved block, schema validation and language routing.
- `make eval`: per language, crop/symptom accuracy on the read-back, top-4 retrieval hit rate, citation correctness, a banned-phrase check.
- Manual demo run in the simulator for each language, including a noisy clip, a photo-only message, an off-topic question and "mera data hatao".
