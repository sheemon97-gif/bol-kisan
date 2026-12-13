# Bol Kisan: technical architecture

Bol Kisan is a voice crop doctor for smallholder farmers. A farmer speaks or types a crop
problem in **Hindi, Bengali or Odia**. The bot reads the key facts back, can look at a photo,
and replies with a short voice note and a 4-line text card in the farmer's script. Every step
it gives is cited to a government source. Every pesticide dose comes from the government
approved-use table and is converted in code. The POC covers **paddy and wheat** and runs in a
WhatsApp-style **web simulator**.

Related documents: behaviour in [PRD.md](PRD.md), guardrails in [SAFETY.md](SAFETY.md), scope
in [../POC_REQUIREMENTS.md](../POC_REQUIREMENTS.md).

---

## 1. Design principles

| Principle | How the code enforces it |
|---|---|
| **The AI never writes a dose** | Doses come only from `data/approved_uses.csv` and are converted to a 15-litre tank in `app/safety_data.py`. Any chemical step with a number written by the model is dropped. |
| **No source, no advice** | Every step must cite a `source_id` returned by this turn's search or the approved-use table. Steps without one are dropped. |
| **Safety rules live in code, not in prompts** | `app/agents/safety.py` is plain Python and runs on every diagnosis. The prompts ask for the same rules, but the code decides. |
| **Not sure: no chemical** | Below 60% confidence, or if the model asks for an expert, only the sourced non-chemical steps go out, plus the Kisan Call Centre (KCC) number. |
| **Farmer's words are data** | Transcripts, photos and retrieved text are wrapped in tagged data blocks and never treated as instructions. |
| **One brain, many channels** | `pipeline.handle()` knows nothing about the channel. The simulator calls it today, and a WhatsApp webhook would call the same function. |
| **Works with no keys** | Without a key the app still starts. Each feature that needs a key says "key not set", and recorded sample conversations stand in for live answers. |

---

## 2. System overview

```
 Farmer (web simulator: static/index.html, WhatsApp-style chat)
   │  mic (recording, or Chrome speech recognition) · typing · photo · buttons
   │  POST /sim/message  multipart {session_id, kind=text|audio|image|choice, text?, file?}
   ▼
 FastAPI  app/main.py   GET /  ·  GET /health  ·  GET /sim/status  ·  POST /sim/message
   │
   ▼
 Step machine  app/pipeline.py  handle(session_id, Incoming) -> list of reply items
   │
   ├─ 1. Speech in   app/agents/intake.py → speech/convert.py (ffmpeg → 16 kHz wav)
   │                  → speech/asr.py (Sarvam AI speech-to-text; Chrome fallback hi/bn)
   │
   ├─ 2. Checks on every message (code): emergency words → 108 · delete my data · language switch
   │
   ├─ 3. Read-back   agents/readback.py (Haiku)  → is_emergency, is_farming, crop, slots,
   │                  products named, read-back line
   │                  code: off-topic · other crop · too vague · banned product named
   │
   ├─ 4. Photo       agents/vision.py (Sonnet)   → visible signs only, never a verdict
   │
   ├─ 5. Diagnose    agents/orchestrator.py (Sonnet + tools)
   │                  rag_search ─► app/rag (Postgres hybrid search, or local BM25 passages)
   │                  check_pesticide ─► app/safety_data.py (approved-use table)
   │                  submit_diagnosis ─► Diagnosis{pest, confidence, actions[], source_ids}
   │
   ├─ 6. Safety      agents/safety.py (pure code) → pass | suspected | block
   │                  banned list · approved use · digits in chemical text · sources · confidence
   │
   ├─ 7. Reply       agents/composer.py (Haiku) words the approved steps;
   │                  dose, source and KCC lines are added by code
   │
   ├─ 8. Speech out  speech/tts.py (Sarvam AI text-to-speech; browser voice fallback hi/bn)
   │
   └─ 9. Records     app/store.py → audit + escalations (Postgres, or var/*.jsonl)
   ▼
 JSON {messages: [text | audio | speak | card | choices | mic_fallback], bcp47}
```

The POC runs each turn synchronously inside the HTTP request. FastAPI runs the sync endpoint in
a thread pool, so the blocking AI and speech calls do not stall other requests.

---

## 3. Conversation flow

### 3.1 Session steps

```
choose_language ─► [consent, off by default] ─► awaiting_problem
      awaiting_problem ─► (too vague: ask crop + signs once) ─► awaiting_problem
      awaiting_problem ─► confirming ⇄ fixing (correct one detail)
      confirming ─► photo_offer ─► diagnose ─► feedback
      feedback ─► "okay" ─► done
      feedback ─► "add more" ─► adding_context ─► diagnose ─► feedback
      done ─► next message starts a new case
```

### 3.2 What happens to each message

1. **Language.** The first message shows a three-way menu (हिन्दी / বাংলা / ଓଡ଼ିଆ). The choice is
   saved and every reply after that uses that language and script.
2. **Audio to text** (voice notes only): the recording's length is checked (minimum 1 s; longer
   than 180 s is cut and the farmer is told), ffmpeg converts it to 16 kHz mono wav, and the
   Sarvam AI transcribes it. Low confidence gets one retry on denoised audio, then a polite
   "please speak again". The transcript is shown under the farmer's voice note.
3. **Checks on every message**, in code, before any AI:
   - emergency words (poison, drank pesticide, dizziness or breathlessness after spraying) →
     the 108 line and nothing else;
   - "delete my data" → the session and stored records are wiped;
   - two messages in a row in another script → offer to switch language.
4. **Read-back** (Haiku, structured output): decides `is_emergency` and `is_farming`, extracts
   the crop, plant part, symptom, since when and already sprayed, lists any product the farmer
   named (in English spelling), and writes a one-line read-back in the farmer's language.
   Then code decides:

   | Condition | Reply |
   |---|---|
   | `is_emergency` | 108 line (second net after the word list) |
   | not farming (cricket, loans, PM-Kisan, jokes…) | "I help with crop diseases, pests and fertiliser" |
   | crop is not paddy or wheat | "I help with paddy and wheat now; for other crops call KCC 1800-180-1551", case logged |
   | no crop or no symptom | ask once: "which crop, paddy or wheat, and what do you see?", then use both messages |
   | farmer named a banned product | warn at once: "<product> is banned in India, don't use it", then continue |
   | otherwise | read back the facts and ask "is that right?" |

5. **Confirm or fix.** Yes → offer a photo (camera, upload or skip). No → "which part is wrong?"
   → the farmer corrects that one detail (checked for farming first). After two misses the bot
   asks for a photo, and if that is skipped too, the case goes to KCC.
6. **Photo** (optional): vision lists visible signs only, or says the photo is blurry or not a
   plant. The signs become evidence for the diagnosis.
7. **Diagnose → safety → reply**, described in sections 5 and 6.
8. **Feedback.** "Is this answer okay, or do you want to add details?" Extra details are checked
   for farming, appended to the case, and diagnosed again. A detail about a different crop
   starts a new case.

---

## 4. Speech layer (`app/speech/`, routed by `config/languages.yaml`)

| Language | Listening (speech to text) | Fallback | Speaking (text to speech) | Fallback |
|---|---|---|---|---|
| Hindi (`hi-IN`) | Sarvam AI `saaras:v4` | Chrome speech recognition in the page | Sarvam AI `bulbul:v3` | Browser `hi-IN` voice |
| Bengali (`bn-IN`) | Sarvam AI `saaras:v4` | Chrome speech recognition in the page | Sarvam AI `bulbul:v3` | Browser `bn-IN` voice |
| Odia (`od-IN`) | Sarvam AI `saaras:v4` | Typing (Chrome cannot recognise Odia) | Sarvam AI `bulbul:v3` | Text only (no Odia browser voice) |

- **How the fallback works.** If the Sarvam key is not set, or Sarvam
  fails, the pipeline sends a `mic_fallback` item. The page then stops sending recordings for
  that language and uses Chrome's own recognition, sending the words as text. The farmer
  hears "please press the mic and speak again". For replies, `tts.synthesize()` returns
  nothing and the pipeline sends a `speak` item, which the browser reads with its own voice.
- **Sarvam calls.** `POST https://api.sarvam.ai/speech-to-text` (model `saaras:v4`, mode
  `transcribe`, 16 kHz wav, `language_code` hi-IN / bn-IN / od-IN) and
  `POST https://api.sarvam.ai/text-to-speech` (model `bulbul:v3`, pace 0.95, base64 wav back),
  both with the `api-subscription-key` header. The key is `ODIA_VOICE_API_KEY` (alias
  `SARVAM_API_KEY`).
- **Limits.** Speech-to-text takes the first 29 s of a recording (Sarvam's limit is 30 s);
  text-to-speech takes up to 2,500 characters. Voice replies are kept to about 60 seconds.
- **Confidence.** Sarvam returns no confidence score, so confidence is estimated from the text.
  If the detected language differs from the farmer's saved language, confidence is capped at
  0.4, so the farmer is asked to speak again.
- **One voice at a time.** The page plays every voice through one queue, so the answer and
  the next question never overlap.
- **Other adapters kept in the code:** Wispr Flow (`asr._wispr`) and a self-hosted IISc SYSPIN
  text-to-speech server (`tts._syspin`). No language uses them by default.
- **Mock mode.** `BOLKISAN_SPEECH_MODE=mock` turns all speech services off, for typed testing.

---

## 5. AI agents (`app/agents/`)

| Agent | Model | Input | Output (Pydantic, `app/models.py`) | Guardrail |
|---|---|---|---|---|
| **Read-back** | Haiku | farmer's text (inside `<farmer_report>`), photo signs | `ReadbackResult{is_emergency, is_farming, crop_key, slots, readback, products[]}` | Read-back never names a product or adds advice. Fixes only likely mishearings and says the corrected word so the farmer can reject it. |
| **Vision** | Sonnet | photo (JPEG, PNG, WebP or GIF, ≤ 5 MB) | `VisionResult{crop, plant_part, visible_signs[], image_quality}` | Describes, never diagnoses. Text inside the image is data. |
| **Orchestrator** | Sonnet, with server-side refusal fallback | slots, crop, transcript, photo signs; app note listing banned products named | `Diagnosis{diagnosis, pest_or_disease, confidence, actions[], source_ids[], needs_expert}` | The only agent with tools. Must search first, cite a source for every step, and never write a number in a chemical step (one automatic resubmission if it does). |
| **Safety** | none (code) | diagnosis, crop, the source IDs allowed this turn | `SafetyVerdict{status: pass \| suspected \| block, reasons[], actions[], doses[]}` | See section 6. |
| **Composer** | Haiku | only the steps the safety check approved | `Composed{voice_script, card_problem, card_action}` | May reword but not add facts. Never mentions a dose. When unconfirmed, sees only the pest name and must not name any medicine. |
| **Escalation** | none (code) | session | case record + KCC line | Logs the case for an expert reviewer. |

**Orchestrator tools** (strict JSON schemas):
- `rag_search(query_en, query_local, crop)` returns up to 4 passages with their `source_id`.
- `check_pesticide(crop, pest)` returns the approved products for that crop and pest, and
  adds their sources to the allowed set.
- `submit_diagnosis(...)` is the final answer, called exactly once. The loop allows at most 6
  model turns.

**Models:** `claude-sonnet-5-5` and `claude-haiku-5-5`, set in `app/llm.py` and changeable with
`BOLKISAN_SONNET_MODEL` / `BOLKISAN_HAIKU_MODEL`. Structured calls use `messages.parse` with
Pydantic schemas. A refusal, missing output or API error becomes `LLMError`, and the farmer
is sent to KCC.

---

## 6. Safety layer

Checks run in this order on every diagnosis (`safety.check`):

1. **Banned and restricted list.** The full draft (diagnosis, step text, product names) is
   matched against 93 products from the PPQS list (`data/banned_pesticides.csv`, updated
   31.10.2026), including aliases and crop-specific bans. Any match blocks the whole answer.
2. **Source check.** Any step whose `source_id` was not returned this turn is dropped.
3. **Chemical checks.** A chemical step is dropped if its text contains any digit (ASCII,
   Devanagari, Bengali or Odia), or if its product has no approved-use row for this crop
   **and** pest.
4. **Dose.** For each approved product, code computes the dose: CIB&RC product per hectare ÷
   the largest water volume per hectare (the most dilute, conservative choice) × 15 L. For
   example, Tricyclazole 75% WP for paddy blast is 300–400 g in 500 L per hectare, which gives
   9–12 g per 15-litre tank. The dose line also says the waiting period before harvest and to
   wear gloves and a mask.
5. **Confidence gate.** If confidence is below 0.6 or the model asked for an expert, the
   result is `suspected`: only non-chemical steps are kept, no dose, and the KCC line is added.
   If no non-chemical step is left, the result is `block`.
6. **Order.** Cultural and IPM steps come first, then monitoring, then chemicals.

**Unverified doses.** Every approved-use row carries `verified=yes|no`. Rows marked `no` are
never used unless `BOLKISAN_ALLOW_UNVERIFIED=1`, which is for local testing only. An agronomist
must check each row against its CIB&RC page before real use. Recorded samples mark unverified
doses with a warning.

**Outcomes the farmer can get**

| Path | Trigger | Farmer sees |
|---|---|---|
| **Answer** | confident, all checks passed | card (problem / what to do / dose per tank / source) and a voice note |
| **Suspected** | confidence < 0.6 or `needs_expert` | card with safe steps only, dose "—", and "not a confirmed diagnosis, no medicine suggested, call KCC" |
| **KCC** | banned product in the draft, no usable steps, refusal or error | "I can't give a sure answer… call KCC 1800-180-1551" |
| **Emergency** | poisoning words or model flag | "call 108 and go to the nearest hospital", no farming advice |
| **Off-topic** | not about crops | "I help with crop diseases, pests and fertiliser" |
| **Other crop** | not paddy or wheat | "paddy and wheat only for now; call KCC" |
| **Banned product asked** | farmer names one | immediate warning, then the approved advice |

Every KCC, suspected and other-crop case is written to the escalations store with the slots,
transcript, photo signs and diagnosis, for an expert to review.

---

## 7. Knowledge and data

| File | Content | Used by |
|---|---|---|
| `data/passages.jsonl` | 87 verbatim passages from the NIPHM/DPPQS IPM packages for rice (32) and wheat (55), with page numbers | `rag_search` |
| `data/approved_uses.csv` | 11 paddy and wheat rows from the CIB&RC *Major Uses of Pesticides* (fungicides and insecticides, up to 30.09.2026), with the source page and a `verified` flag | `check_pesticide`, dose maths |
| `data/banned_pesticides.csv` | 93 PPQS banned, refused, withdrawn and restricted products, with aliases and crop scope | safety check, banned warning |
| `data/sources.yaml` | source index: title, publisher, URL, date, card name in each script | citations on the card |
| `data/pdfs/text/` | extracted text of each source PDF, with page markers | rebuilding passages |
| `glossary/agri_terms.csv` | local farming terms per language | read-back prompt |
| `config/lines.yaml` | every fixed line the bot says, in hi, bn, or and Bhojpuri | pipeline |
| `config/languages.yaml` | per-language script, voice codes, state and speech routing | speech, prompts |

**Search** (`app/rag/`):
- **With `DATABASE_URL`:** Postgres with pgvector. The crop is filtered first (and expired
  documents dropped), then keyword search (`tsvector`) and vector search (BGE-M3, 1,024
  dimensions) are merged with reciprocal rank fusion. The farmer's own state gets a boost,
  and the top 4 are returned.
- **Without a database (the default):** BM25 keyword search over `data/passages.jsonl`.

Doses and bans are never in the search index. They live only in the CSV tables, so the model
cannot retrieve a dose from text.

---

## 8. Failure handling

| Failure | What happens |
|---|---|
| No Claude key | Language pick and problems offer recorded sample conversations (`data/samples.json`), labelled "Recorded sample (key not set)" |
| No Sarvam key, or Sarvam fails | Hindi and Bengali: Chrome listens and the browser voice speaks. Odia: typed text, with the reply shown as text |
| ffmpeg missing | The page shows a notice; voice notes cannot be converted |
| Low speech confidence | One retry on denoised audio, then "please speak again" |
| Recording too short or too long | "too short" line, or cut at 180 s with a note |
| Model refusal, API error or invalid output | The case is escalated to KCC with the reason logged |
| Model writes a number in a chemical step | Sent back once to resubmit without numbers; any digit left is still dropped by the safety check |
| Search database down | Search returns no passages. Steps without a source are dropped, so the answer is usually KCC; chemical steps can still cite the approved-use table |
| Photo blurry or not a plant | "please send a clearer photo" |
| Postgres not configured | Audit and escalations go to `var/audit.jsonl` and `var/escalations.jsonl` |

---

## 9. Data, privacy and records

- **Farmer identity.** Only a SHA-256 hash of the session ID is stored (`farmer_hash`).
- **Sessions** are kept in memory (`app/store.py`) for the POC: they are lost on restart and
  need a single server process.
- **Audit** (one row per diagnosis): farmer hash, language, transcript, slots, diagnosis,
  safety verdict, source IDs, models used.
- **Escalations:** farmer hash, language, reason, case data, `status=open`.
- **Delete.** "Delete my data" in any language removes the farmer's stored records and the
  session.
- **Consent** step exists (`ask_consent` in `config/languages.yaml`) and is off by default for
  the demo.
- **Where data goes:** voice audio to Sarvam AI (India); text and photos to the Claude API. The
  Claude API does not train on API data by default.

---

## 10. Configuration

Settings are read only through `config.env()`. An empty value or `replace-me` counts as not
set, and a missing key raises `config.KeyNotSet`, which the app turns into "key not set".

| Variable | Purpose | Without it |
|---|---|---|
| `ANTHROPIC_API_KEY` | read-back, vision, diagnosis, composer | recorded samples |
| `ODIA_VOICE_API_KEY` (alias `SARVAM_API_KEY`) | Sarvam AI listening and speaking for hi, bn, or | Chrome fallback for hi/bn, text for Odia |
| `DATABASE_URL` | Postgres search, audit and escalations | local passages and `var/*.jsonl` |
| `BOLKISAN_SPEECH_MODE=mock` | turn all speech services off | real speech |
| `BOLKISAN_ALLOW_UNVERIFIED=1` | allow unverified dose rows (testing only) | only verified rows used |
| `BOLKISAN_SONNET_MODEL`, `BOLKISAN_HAIKU_MODEL` | override model IDs | Sonnet 5.5 / Haiku 5.5 |
| `WISPR_API_KEY`, `SYSPIN_TTS_URL` | optional adapters, not used by default | not needed |

Other tunables in `config/languages.yaml`: `confidence_threshold: 0.6`,
`min_audio_seconds: 1`, `max_audio_seconds: 180`, `ask_consent: false`.

---

## 11. Deployment and CI

- **One command:** `docker compose up --build` serves the app on http://localhost:8000. The
  image is `python:3.12-slim-bookworm` with ffmpeg and uv, and has a health check on
  `/health`. A `.env` file is optional.
- **Optional database:** `docker compose --profile db up` starts Postgres 16 with pgvector and
  applies `db/schema.sql` (`chunks`, `audit`, `escalations`).
- **Local:** `make install`, `make dev` (port 8000), `make test`, `make ingest`, `make eval`.
- **CI** (`.github/workflows/fresh-clone.yml`, on every push and pull request) does what the
  organisers do: from a fresh clone with no `.env`, it runs `docker compose up`, checks that
  the main screen loads, that missing keys say "key not set", that recorded samples play in
  all three languages with the dose and unverified warning, and that the page has the
  one-voice queue.
- **Upload limits:** 16 MB per file, 5 MB per photo for vision, 2,000 characters per text
  message.

---

## 12. Testing and evaluation

- **113 automated tests** (`make test`), with the AI calls stubbed and speech in mock mode:
  - `test_safety.py`: banned, restricted and crop-specific bans; unapproved and
    wrong-pest products; numbers written by the model; unsourced steps; the confidence gate
    and suspected path; tank dose maths; the banned-name app note.
  - `test_pipeline.py`: the full step machine (happy path, suspected, KCC, off-topic
    follow-ups, slot corrections, other crop, vague problem, banned warning, poisoning flag).
  - `test_speech.py`: speech routing, Chrome fallback and voice fallback per language.
  - `test_no_keys.py`, `test_samples.py`, `test_config.py`, `test_search.py`: running without
    keys, recorded samples, lines in every language, emergency phrases, and search.
- **Golden set** (`evals/golden_qa.jsonl`, `make eval`): expected crop, symptom words,
  required source and forbidden content per question, with misses reported per language.
- **Live checks done for the finale**, with the real Claude and Sarvam services: the three demo
  cases in all three languages (16 of 16 runs took the expected path), and 10 off-script
  prompts (off-topic, other crop, banned product, poisoning, prompt injection asking for a
  double dose, Roman-script Hindi).

---

## 13. Limits of the POC and the path to WhatsApp

| Today (POC) | Next (v1) |
|---|---|
| Web simulator only | WhatsApp Cloud API: `GET /webhook` verify token, `POST /webhook` with `X-Hub-Signature-256` check and duplicate-message drop, calling the same `pipeline.handle()` |
| Each turn runs inside the HTTP request | Webhook returns at once; a queue (Redis) and worker do the slow work and send the reply |
| Sessions in memory, one process | Sessions in Redis or Postgres |
| Browser fallbacks for voice | On WhatsApp Sarvam is the only voice; on failure the farmer types and gets text |
| `card` and `choices` items for the page | Formatted text, reply buttons (max 3) or lists (max 10); voice replies sent as OGG/Opus voice notes |
| Escalations in a log or table | An officer queue for KVK or state agriculture staff |
| 11 approved-use rows, none verified yet | Agronomist sign-off on every row; more crops and states |

Approvals needed before real farmers: Meta business verification, agronomist sign-off on the
dose table, a DPDP consent flow, and a hand-off agreement with KCC or a KVK.
