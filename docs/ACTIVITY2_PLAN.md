# Activity 2 plan: prototype prompt for the dialect-first crop doctor

Nov 17, 2026

## Summary

This is the plan for the Activity 2 prompt (80–800 words, due 27 Nov), for the team to review before we write it. The prototype is **Bol Kisan**, a WhatsApp voice bot for smallholder farmers in Bihar, Jharkhand, West Bengal and Odisha who speak **Bhojpuri, Maithili, Bengali or Odia**. A farmer describes a crop problem in a voice note. The bot reads the key facts back in the same language and can look at a photo. It then replies with a short voice note and a text card in that language's script. Every action in the reply is cited to a state agricultural university's package of practices or a CIB&RC approved use.

- **Two layers.** The submitted prompt keeps the form's four headings and stays under 800 words. Its first instruction makes Claude Code create `CLAUDE.md`, 5 skills, 3 dev subagents, `settings.json` and the docs. The full detail in this tab goes into those docs.
- **Four languages, one pipeline.** Each language gets a pack: glossary columns, reply examples, speech settings and 10 test clips. Hindi is the fallback, mostly for Jharkhand.
- **Speech: Wispr Flow first.** Wispr Flow transcribes Hindi and Bengali. Odia, Maithili and Bhojpuri go to government-backed models (BHASHINI, IISc, IIT Madras's AI4Bharat) until Wispr supports them. Wispr Flow only does speech-to-text, so spoken replies come from public text-to-speech models, including IISc's Bhojpuri and Maithili voices.
- **Backend.** FastAPI webhook → Redis queue → one worker per message: fetch and convert, speech to text, agents, safety check, text to speech and send. Postgres with pgvector holds sessions, documents and the audit log. A web simulator gives the same flow if WhatsApp setup stalls.
- **Agents.** 8 runtime steps. Only the diagnosis orchestrator (Claude Sonnet) chooses tools; doses, bans, consent and routing are plain code.
- **Safety.** Doses come only from approved-use tables, banned products are blocked in code, and uncertain cases go to a person or the KCC number (1800-180-1551). Consent and deletion follow the DPDP Act.
- **What already exists.** Odisha and West Bengal already send farmers voice advisories by phone. Bol Kisan answers the farmer's own question, takes photos, works on WhatsApp, and covers Bhojpuri and Maithili speakers, who have no such service.

## What Activity 2 asks, and how it fits in 800 words

The form judges one thing: is the prompt detailed enough that **two builders would produce nearly the same prototype**? It names four parts: *Your users and their languages*, *The voice flow, step by step*, *What the product says or shows back*, and *Noise, accents, mixed languages and misheard input*. The prompt must be 80–800 words.

The team also wants the prompt to cover the Claude Code files, backend, agents, guardrails and RAG. All of that won't fit in 800 words of prose, so the plan splits it into two layers:

| Layer | Where it lives | Who reads it | Size |
| --- | --- | --- | --- |
| Submitted prompt | The Activity 2 form, and pasted into Claude Code as the first message | Judges and Claude Code | ≤ 800 words |
| Build spec | This doc, later copied into the repo as `docs/PRD.md`, `docs/ARCHITECTURE.md` and `docs/SAFETY.md` | Claude Code during the build, and the team | No limit |

- The prompt uses the form's four labels as its headings, so a judge can tick them off.
- After those come three short blocks: **Build spec** (stack and pipeline in one list), **Files to create first** (paths only) and **Rules** (guardrails and RAG, one line each).
- The prompt's first instruction tells Claude Code to write `CLAUDE.md`, the skills and the docs *before any code*, using the prompt's own content. The team then pastes this doc's sections into those docs.
- Every value in the prompt is concrete: thresholds, retry counts, file paths, crops. Vague words like "robust" or "user-friendly" are what make two builds come out different.

## Prototype scope

**Who it is for.** Smallholder farmers in four eastern states, speaking their own language:

| Language | Main farming areas | Speakers (Census 2011, mother tongue) | Script on the text card |
| --- | --- | --- | --- |
| Bhojpuri | West Bihar: Bhojpur, Buxar, Rohtas, Saran, Siwan, the Champarans | about 5.06 crore | Devanagari |
| Maithili | North Bihar: Darbhanga, Madhubani, Sitamarhi, Saharsa, Supaul | about 1.36 crore | Devanagari |
| Bengali | West Bengal: Bardhaman, Hooghly, Nadia, Murshidabad, Purulia | about 9.7 crore | Bengali |
| Odia | Odisha: the coastal districts and Sambalpur–Bargarh in the west | about 3.75 crore | Odia |

- In Bihar and Jharkhand, farmers mix their language with Hindi. Everyone uses English words for inputs ("urea", "DAP", brand names).
- Jharkhand is the mixed case: many farmers there speak Hindi, Khortha, Nagpuri or Santali. The prototype answers them in Hindi.
- Many farmers read little but already send WhatsApp voice notes.
- **What already exists:** Odisha's Krushi Samruddhi Helpline (formerly Ama Krushi) and West Bengal's Krishikatha send weekly voice advisories by phone. Bharat-VISTAAR's 155261 line works only in Hindi and English. Bhojpuri and Maithili speakers have no voice service in their own language.

| In the prototype | Left out |
| --- | --- |
| A voice note in Bhojpuri, Maithili, Bengali, Odia or Hindi, then a read-back, an optional photo, and a cited diagnosis and action sent as a voice note plus a text card in the farmer's script | Santali, Khortha, Nagpuri and other Jharkhand languages; the rest of India |
| 5 crops: paddy (grown in all four states), wheat, potato, mustard and brinjal, with their main pests and diseases from each state's packages of practices | Other crops, livestock, fisheries |
| A day-3 voice follow-up asking "better or worse?" | Live phone calls |
| Handover to a person: a KVK reviewer queue, plus the Kisan Call Centre number 1800-180-1551 | Payments, marketplace, credit, insurance |
| Two entry points on one backend: the WhatsApp Cloud API test number (5 recipients: one per language plus one spare) and a web simulator with a mic button | A Play Store app |

**Proposed acceptance targets** (team to confirm):

- On 40 recorded clips (10 per language), the read-back gets crop and symptom right in at least 8 of 10 for each language.
- Every answer that names a product cites a CIB&RC approved use.
- No banned or restricted product is ever suggested.
- The reply's voice and text are in the language the farmer chose.
- The webhook replies within Meta's 10-second limit, and the full reply reaches the farmer within about a minute.

## Claude Code project files

Claude Code reads these files from the repo. This plan has two kinds of agent, and they must not be mixed up:

- **Dev subagents** (listed below, in `.claude/agents/`) help the team *build* the prototype.
- **Runtime agents** (in the agentic architecture section, in `app/agents/`) are part of the *product* itself.

| Path | What it holds | Notes |
| --- | --- | --- |
| `CLAUDE.md` | One-line product brief, stack, run/test/eval commands, folder map, hard rules. Hard rules: never invent a dose; every advice line cites a source; always reply in the farmer's chosen language and script; voice replies stay under 60 seconds | Loaded in every session. Keep it short and point to `docs/` |
| `docs/PRD.md` | The four form sections in full: users, flow, replies, edge cases | The source of truth for how the bot behaves |
| `docs/ARCHITECTURE.md` | Backend diagram, agent contracts (input and output JSON), data model |  |
| `docs/SAFETY.md` | Guardrail table, escalation rules, DPDP handling |  |
| `config/languages.yaml` | For each language (`bho`, `mai`, `bn`, `or`, `hi`): ASR provider and model, TTS provider and voice, script, fallback language, folder of recorded lines | Switching a provider is a config change, not a code change |
| `.claude/skills/whatsapp-cloud-api/SKILL.md` | Webhook verification and the `X-Hub-Signature-256` check; media download within 5 minutes; sending `audio` with `voice: true`; list messages for choosing a language; the 24-hour window and templates | Project skills live at `.claude/skills/<name>/SKILL.md`. The `description` line tells Claude when to load the skill |
| `.claude/skills/indic-voice-pipeline/SKILL.md` + `scripts/convert.sh` | ffmpeg commands (ogg/opus to 16 kHz mono wav, and back), the ASR and TTS adapters (Wispr Flow, BHASHINI pipeline calls, self-hosted IISc and AI4Bharat models), routing by language, confidence rules |  |
| `.claude/skills/agri-rag-ingest/SKILL.md` | How to add a source to `data/sources.yaml`, chunking rules for Hindi, Bengali, Odia and English PDFs, metadata schema, the re-index command |  |
| `.claude/skills/safety-guardrails/SKILL.md` | Checklist for any change that touches advice text: banned list, approved-use check, dose maths, escalation |  |
| `.claude/skills/regional-response-style/SKILL.md` + `examples/bhojpuri.md`, `maithili.md`, `bengali.md`, `odia.md` | How replies sound in each language: short sentences, numbers said aloud, local units (per 15-litre tank, per bigha or acre), 10 good and 5 bad sample replies per language | A native speaker reviews each file |
| `assets/prompts/<lang>/` | About 15 fixed lines per language recorded by native speakers: greeting, consent, read-back frames, "please re-record", handover | Played as-is, so the most-heard lines sound native |
| `.claude/agents/rag-curator.md` | Dev subagent that turns PDFs into chunks with metadata and flags sources with no date | Frontmatter needs `name` and `description`. Set `tools` to Read, Grep, Bash |
| `.claude/agents/safety-reviewer.md` | Dev subagent that reviews changes for broken guardrails | Read-only tools |
| `.claude/agents/eval-writer.md` | Dev subagent that writes golden test cases, runs `make eval` and reports misses per language |  |
| `.claude/settings.json` | Permissions: deny reading `.env` and `secrets/**`; allow `pytest`, `ffmpeg` and `make`. Hook: run the formatter after each edit to a `.py` file | Shared with the team through git |
| `.mcp.json` (optional) | A Postgres MCP server for inspecting the database, using `${DATABASE_URL}` | Only if the team wants it |
| `.env.example` | `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, `WHATSAPP_APP_SECRET`, `VERIFY_TOKEN`, `ANTHROPIC_API_KEY`, WISPR\_API\_KEY, BHASHINI\_USER\_ID, BHASHINI\_API\_KEY, `DATABASE_URL` | The real `.env` is never committed |
| `data/sources.yaml` | Every source: URL, publisher, state, date, crop, language, licence | Drives ingestion |
| `data/approved_uses.csv`, `data/banned_pesticides.csv` | CIB&RC major uses (crop, pest, product, dose, waiting period) and the PPQS banned and restricted list | Loaded as SQL tables, not as RAG text |
| `glossary/agri_terms.csv` | One row per concept, with columns `bhojpuri, maithili, bengali, odia, hindi, english, type` (crop, pest, symptom, unit, product) | Feeds ASR hints and query rewriting |
| `evals/golden_qa.jsonl` + `evals/audio/<lang>/` | 10 clips per language. For each: expected crop and symptom, the source that must be cited, phrases that must not appear |  |
| `Makefile` | `make dev`, `make test`, `make ingest`, `make eval`, `make sim` |  |

Custom slash commands are now part of skills, so the repo doesn't need a separate `.claude/commands/` folder.

## Backend architecture

&#91;embedded content: backend · webhook, queue, worker pipeline, shared stores\]

The webhook only checks and queues the message. All the slow work (download, speech to text, Claude, text to speech) runs in a worker, because Meta requires a reply to the webhook within 10 seconds.

| Component | Tech | What it does |
| --- | --- | --- |
| Gateway | FastAPI | `GET /webhook` verifies the token. `POST /webhook` checks `X-Hub-Signature-256`, drops duplicate message IDs, checks consent, queues the job and returns 200 right away. `POST /sim` does the same for the web simulator |
| Job queue | Redis + RQ (or Celery) | Retries 3 times with backoff. Failed jobs go to a dead-letter list that the team can see |
| Fetch + convert | httpx + ffmpeg | Downloads the media within its 5-minute link life. Converts `audio/ogg; codecs=opus` to 16 kHz mono wav and shrinks photos. Saves originals to object storage |
| Speech to text | Adapter: Wispr Flow (Hindi, Bengali); BHASHINI and IISc models (Odia, Maithili, Bhojpuri) | Returns `{text, language, confidence}`. Which provider is used is set in config, so the team can switch after testing |
| Agents | Claude Sonnet and Haiku via the API | The runtime agents in the next section |
| Safety checker | Python rules + Haiku | Blocks banned or unapproved products, wrong doses and off-topic answers |
| Speak + send | TTS adapter + ffmpeg + Cloud API | WAV to mono OGG/OPUS under 16 MB, sent with `"voice": true`, followed by the text card. A follow-up after 24 hours uses a utility template |
| Postgres | Neon or Supabase | Tables: `farmers` (phone hash, district, crops, consent), `sessions` (step, slots), `messages`, `answers` (sources, verdict), `audit` |
| pgvector index | Same Postgres | Chunks, embeddings and full-text index, plus the `approved_uses` and `banned` tables |
| Object storage | S3-compatible bucket | Audio and photos, deleted after 30 days |
| Scheduler | RQ scheduler or cron | Puts day-3 follow-up jobs on the queue |
| Expert queue | A simple admin page | A KVK reviewer sees the case, transcript and draft answer, then replies or calls back |
| Web simulator | One HTML page with a mic button | Records audio in the browser, posts it to `/sim` and plays the reply. This is the fallback if WhatsApp setup stalls |

### Speech routing by language: Wispr Flow first

Wispr Flow is the hackathon sponsor, so it handles every language it supports. The other three languages go to government-backed models until Wispr adds them. Wispr Flow only does speech-to-text, so every spoken reply comes from a public text-to-speech model.

| Language | Speech to text | Text to speech | Notes |
| --- | --- | --- | --- |
| Hindi (fallback) | Wispr Flow | BHASHINI TTS | Wispr says its accuracy is strongest in widely spoken languages such as Hindi, and it also handles Hinglish |
| Bengali | Wispr Flow, with the language set explicitly | IISc SYSPIN Bengali voice, or BHASHINI TTS | Wispr can't detect Bengali from speech alone, so the adapter always passes the farmer's saved language |
| Bhojpuri | BHASHINI Bhojpuri models (IIT Madras, IISc); IISc's RESPIN Bhojpuri model as a backup | IISc SYSPIN Bhojpuri voice (male and female) | Fills the Bhojpuri voice gap. SYSPIN was built for agriculture and finance |
| Maithili | BHASHINI: AI4Bharat IndicConformer, Maithili model | IISc SYSPIN Maithili voice (male and female) |  |
| Odia | BHASHINI: AI4Bharat IndicConformer, Odia model | BHASHINI TTS (IIT Madras), or AI4Bharat Indic Parler-TTS | Odisha's government works with BHASHINI on Odia speech tools |

**How the adapter works:**

- `config/languages.yaml` names the provider for each language. Every provider's result is returned as the same `{text, language, confidence}`. If a provider gives no confidence score, the adapter treats empty or very short text as low confidence and relies on the read-back.
- BHASHINI is called through its pipeline API: register on the ULCA portal for keys, then make one config call followed by compute calls. The SYSPIN voices are open models the team can host itself.
- If Wispr Flow adds Odia, Maithili or Bhojpuri, only one config line changes. Our 40 test clips and the glossary would give Wispr a ready-made benchmark for those languages, which is a concrete "ask" for the pitch.
- **Day-1 checks:** run all 40 clips through each language's provider; confirm each model's licence allows a public demo; confirm how the Wispr API takes the language setting.

## Agentic architecture (runtime agents)

&#91;embedded content: runtime agents · 8 steps, 4 orchestrator tools, 1 safety gate\]

These agents are part of the product and live in `app/agents/`. Each one is a small Python function with a fixed JSON input and output, and they share one `session` row in Postgres. Only the orchestrator decides which tools to call. The other agents run in a fixed order, which keeps the prototype predictable and easy to test.

| # | Agent | Model or code | Input → output | If it fails |
| --- | --- | --- | --- | --- |
| — | Gateway | Code, no LLM | Webhook → checked, de-duplicated job; new numbers get the consent notice first | Return 200 and log the error |
| 1 | Voice intake | ASR adapter + glossary + Haiku clean-up | Audio → `{transcript, language, dialect, asr_confidence}` | Confidence < 0.6: clean the audio and retry, then ask the farmer to re-record |
| 2 | Read-back + clarify | Haiku | Transcript → slots `{crop, plant_part, symptom, since_when, already_sprayed}` and a read-back line. Loops until the farmer confirms | After 2 misses: ask for a photo or escalate |
| 3 | Vision | Claude Sonnet (image input) | Photo → `{crop, plant_part, visible_signs, image_quality}`. Treated as evidence, never as the verdict | Blurry photo: ask for a close-up in daylight |
| 4 | Diagnosis orchestrator | Claude Sonnet with tools: `rag_search`, `check_pesticide`, `agromet_lookup`, `ask_farmer` | Slots + vision + farmer profile → `{diagnosis, confidence, actions[], source_ids[]}` | Confidence below the threshold, or no source: escalate |
| 5 | Safety checker | Python rules first, then a Haiku policy review | Orchestrator JSON → `pass`, `fix` (one retry) or `block` | Block: escalate, and say nothing about chemicals |
| 6 | Composer + TTS | Haiku + the regional-response-style skill + TTS adapter chosen by language | Approved JSON → script in the farmer's language (about 60 seconds spoken), voice note, 4-line text card | TTS fails: send the text card alone |
| 7 | Escalation | Code | Case → expert-queue ticket + message with the KCC number and when to expect a callback | — |
| 8 | Follow-up | Scheduler + composer | 3 days later → a template message asking "better or worse?"; "worse" goes to escalation | — |

**Orchestrator system prompt, in short:**

- Answer only about crops and livestock.
- Use only facts from the tool results, and cite a `source_id` for each action.
- Put cultural and IPM steps before chemicals.
- Name a chemical only if `check_pesticide` returns an approved use for this crop and pest.
- When unsure, call `ask_farmer` once, then stop.
- Output JSON only.

**Why so few LLM calls:** a typical message uses 3–4 calls (intake clean-up, read-back, orchestrator, composer), plus the safety review. Doses, bans, consent and routing are plain code, so they behave the same on every run.

## RAG: answering from government documents

**Corpus for the prototype: one state university per state, plus central sources.** Narrative documents go into the vector index. Anything with doses or bans goes into SQL tables, because the bot must quote those exactly and never paraphrase them.

| Source | What it gives | Stored as | Refresh |
| --- | --- | --- | --- |
| Bihar: BAU Sabour and RPCAU Pusa packages of practices | Varieties, sowing, fertiliser, pest and disease control, crop by crop (Hindi or English) | Vector chunks | Each season |
| Odisha: OUAT Bhubaneswar packages of practices and district agro-advisory bulletins | The same, plus weekly advice; bulletins come in English and Odia | Vector chunks | Season / weekly |
| West Bengal: BCKV and UBKV packages of practices, and the state's Matir Katha portal | The same, for south and north Bengal (Bengali or English) | Vector chunks | Each season |
| Jharkhand: Birsa Agricultural University, Ranchi | The same for Jharkhand (Hindi or English) | Vector chunks | Each season |
| ICAR-CRIDA district contingency plans for all four states | District crop situations, suitable varieties, what to do in a dry spell or flood | Vector chunks | Yearly |
| CIB&RC *Major uses of pesticides* (PPQS) | Approved crop × pest × product × dose × waiting period | SQL table `approved_uses` | Monthly |
| PPQS list of banned, refused and restricted pesticides (updated Aug 2025) | Products the bot must never suggest, and crop-specific bans (e.g. monocrotophos on vegetables) | SQL table `banned` | Every run, as a check |
| IMD / GKMS district agromet advisories from each state university's field unit | This week's weather-linked advice, e.g. "don't spray before rain" | Vector chunks with a 7-day expiry | Twice a week |
| KVK district advisories | Local pest alerts | Vector chunks | Weekly |
| Agmarknet prices (stretch) | Mandi prices | API call, not stored | Live |

**Ingestion** (`make ingest`, run by the rag-curator subagent during the build):

1. Read `data/sources.yaml` and download each PDF. Extract text with pdfplumber; use Tesseract OCR (Hindi + English) for scanned pages.
2. Split by heading, then crop, then pest or disease, into chunks of about 300–500 tokens with a small overlap. Keep each table row whole.
3. Tag each chunk with: `source_id, publisher, doc_date, crop, pest_or_disease, state, district, season, language, page, url, valid_until`.
4. Store the original text and an English gloss. Index both with Postgres full-text search (BM25-style) and BGE-M3 multilingual embeddings in pgvector.

**Retrieval** (the `rag_search` tool):

- The confirmed slots, in whichever of the four languages, are rewritten into an English query plus one in the state's document language (Hindi, Bengali or Odia). This uses the glossary and a cheap Claude call.
- Filter by crop, then state or district, then season. The farmer's district puts their own state university's documents first.
- Run keyword and vector search, merge them with reciprocal rank fusion, and pass the top 4 chunks to the orchestrator with their ids.
- Test Odia and Bengali retrieval early. If native-script search is weak, search the English gloss stored with each chunk.

**Grounding rules:**

- Every recommendation carries a `source_id:page`, and the text card shows the source's short name (e.g. "BAU Sabour, gehun PoP").
- If no chunk passes the relevance threshold, the bot says it doesn't know and hands over to a person. It does not guess.
- Doses come only from `check_pesticide`, which reads the `approved_uses` row. Code converts the dose to "per 15-litre tank"; the LLM never writes a dose number itself.
- Expired advisories are dropped. A source with no date is flagged and left out.

**Evaluation:** 30 golden questions. Measure whether the right chunk is in the top 4 and whether the citation is correct. These run in `make eval` on every change.

## Guardrails, security and privacy

Wrong pesticide advice can poison a farmer or ruin a crop, and 55–73% of farmers don't read pesticide labels. So the safety rules are written in code wherever possible, and the LLM is the last line of defence, not the first.

| Risk | Guardrail | Enforced in |
| --- | --- | --- |
| Bot drifts into a general chatbot | Meta has banned general-purpose AI chatbots on the WhatsApp Business API since 15 Jan 2026. A farming-only intent check runs first; anything off-topic gets a polite one-line refusal and a menu | Gateway + intake |
| A banned or wrong product is suggested | Every product name in a draft is matched against `banned` and `approved_uses` for that crop and pest. A banned or unapproved match blocks the answer. Restricted products, e.g. aluminium phosphide, which only approved operators may use, are never suggested | Safety checker (code) |
| Wrong dose | The dose is copied from the approved-use row and converted by code. The waiting period before harvest is always said aloud, along with "wear gloves and a mask" | `check_pesticide` + composer template |
| Unsure diagnosis | If the diagnosis is shaky: ask one more question, ask for a photo, or hand over. Never give a chemical dose for an unconfirmed diagnosis. Cultural and IPM steps come first | Orchestrator rules + safety checker |
| Made-up facts | The output must be JSON (`diagnosis, confidence, actions[], source_ids[]`) and is checked against a schema. Every action needs a source. The composer may reword but not add facts | Orchestrator + composer |
| Prompt injection (in voice notes or documents) | Transcripts and retrieved chunks are treated as data, never as instructions. Tools are on an allowlist, and no tool can message any number except the sender's | System prompt + tool layer |
| Poisoning or medical emergency | Stop farming advice and tell them to get medical help now and call 108. No medical advice | Intake keyword check + safety checker |
| Cases the bot can't handle | Hand over to a person: a ticket in the KVK reviewer queue, and the farmer gets the KCC number 1800-180-1551 | Escalation agent |

**Security:**

- Verify `X-Hub-Signature-256` with the app secret, and use the webhook verify token. Drop duplicate message IDs.
- Secrets live in env vars or a secret manager. Claude Code is denied read access to `.env`.
- HTTPS only. Check media size and type before processing.
- Rate-limit each phone number (proposed: 20 messages an hour) and set daily token budgets.
- Database roles get only the access they need. Pin dependency versions.
- Keep an audit log of every answer, with the transcript, sources, model versions and safety verdict.

**Privacy (DPDP Act):** The DPDP Rules were notified on 13 Nov 2025. The main duties (notice, consent, security, retention) apply from 13 May 2027, but the prototype follows them now:

- On the first message, send a WhatsApp list message to choose a language (Bhojpuri, Maithili, Bengali, Odia, Hindi). Then play a short consent notice, recorded in that language; the farmer agrees with "haan", "hyan" or "ha".
- Collect only the phone number, district, crops and language. Never Aadhaar or land records.
- Delete audio and photos after 30 days. Pseudonymise transcripts in logs.
- A spoken or typed delete request in any of the languages (e.g. "mera data hatao") deletes the farmer's record.
- Host in an India region.

## Noise, accents, mixed languages and misheard input

This is the form's fourth heading, and the area where two builds would differ most if it is left vague. Speech recognition has hit 66% error rates on noisy, multi-speaker farm audio, and with four languages there is one more way to go wrong: guessing the wrong language. So the design assumes the first transcript is often wrong and **always reads the key facts back**. The lines below are drafts in Roman script; a native speaker of each language should fix them.

| Situation | How it is detected | What the bot does or says |
| --- | --- | --- |
| Which language? | Chosen on the first message from a WhatsApp list; checked on every note by language ID | Reply in the saved language. If two notes in a row come in a different language, ask (in that language) whether to switch |
| Close languages confused (Bhojpuri vs Maithili vs Hindi; Bengali vs Odia) | Language-ID confidence is low | Keep the saved language and let the read-back catch errors. Never switch on one note |
| Background noise (pump, tractor, wind, a crowd) | ASR confidence below 0.6, or a very short transcript | Clean the audio with an ffmpeg filter and retry once. If it is still low, play the recorded "please re-record from a quieter spot" line in the farmer's language |
| Several people talking | Overlapping speech, low confidence | Use the clearest speaker, then rely on the read-back to confirm |
| Dialects within a language | Dialect tag from intake | The glossary carries local words: Odia from Sambalpur or Koraput, Bengali from Purulia or north Bengal, Maithili with Bajjika or Angika influence, western vs eastern Bhojpuri. E.g. *dhaan / dhan / dhana* → paddy, *poka* → insect, *maahu* → aphid, *jhulsa* → blight |
| Hindi or English mixed in (urea, DAP, brand names) | Code-mixed ASR output | Brand names are matched to the active ingredient through the product table. Units are kept as the farmer said them |
| A key fact is misheard (crop, symptom, product, amount) | Always checked | Read back crop + symptom + how long. Drafts: **Bhojpuri** "Raua kahat bani ki dhaan ke patta piyar ho gail ba, ek hafta se. Theek ba?" **Maithili** "Ahan kahi rahal chhi je dhaanak patta piyar bha gel achhi, ek hafta sa. Theek chhai?" **Bengali** "Apni bolchhen dhaner pata holud hoye gechhe, ek soptaho dhore. Thik to?" **Odia** "Apana kahuchhanti dhana patra haladia padiyauchhi, gote saptaha hela. Thik ta?" If the farmer says no, re-ask only that fact as a choice. After 2 misses, ask for a photo or hand over |
| Numbers | Always checked | Any number the farmer gives is repeated back. Numbers in replies are spoken as words in the farmer's language |
| Empty, silent or very long note | Duration under 1 second or over 3 minutes | Ask again, or use only the first 3 minutes and say so |
| Typed text, or a photo with no voice | Message type and script | Text goes through the same pipeline; the script (Devanagari, Bengali, Odia) helps pick the language. A photo alone gets "which crop is this?" in the saved language |
| A language outside the five (e.g. Santali) | Language ID | Reply in Hindi that only these five are supported for now, and give the KCC number |
| Off-topic (loans, politics) | Intent check | A polite redirect back to farming questions |

## Outline of the 800-word prompt

The final prompt follows this order. The budgets add up to about 770 words, which leaves room for edits.

| # | Heading in the prompt | What goes in it | Words |
| --- | --- | --- | --- |
| 0 | *(opening lines)* | Role and goal: "Build Bol Kisan, a WhatsApp voice bot that helps smallholder farmers in Bihar, Jharkhand, West Bengal and Odisha diagnose crop problems in Bhojpuri, Maithili, Bengali or Odia." Then: "First create the files listed under Files, then build in this order." | 45 |
| 1 | Your users and their languages | The four languages with their states and scripts, Hindi as fallback, mixing with Hindi and English, low literacy, why voice | 110 |
| 2 | The voice flow, step by step | 9 numbered steps: choose language → consent → voice note → transcribe → read-back → photo (optional) → diagnose with RAG → safety check → voice reply + text card, then the day-3 follow-up | 140 |
| 3 | What the product says or shows back | Reply format (60-second voice note, 4-line text card in the farmer's script: problem, what to do, dose per tank, source), one sample reply, the handover message | 80 |
| 4 | Noise, accents, mixed languages and misheard input | The table from the section above, one line per case, with the thresholds (0.6 confidence, 2 retries, 2 notes before switching language, 3-minute cap) | 105 |
| 5 | Build spec | FastAPI, Redis queue, Postgres + pgvector, ffmpeg, ASR and TTS adapters routed by `config/languages.yaml`, Wispr Flow for Hindi and Bengali speech, BHASHINI and IISc models for the rest, Claude Sonnet and Haiku, the agent list with one line each, web simulator | 95 |
| 6 | Files to create first | `CLAUDE.md`, the 5 skills, the 3 dev subagents, `settings.json`, the docs, `config/languages.yaml`, data and eval files, paths only | 80 |
| 7 | Rules | Doses only from CIB&RC rows; banned list blocks; cite every action; farming only; DPDP consent and deletion; secrets never read | 85 |
| 8 | Done means | The acceptance targets from the scope section, as tests | 35 |

**Writing rules for the prompt:**

- Use imperative, numbered steps and real values.
- Put sample lines in Roman script (one per language at most). Tell Claude Code to keep native-script versions in the `examples/` files.
- Don't explain *why* anything is the way it is; the docs carry the reasons.
- Check the word count with a counter before submitting.

## Open decisions for the team

| Decision | Options | Recommendation | Why |
| --- | --- | --- | --- |
| Languages | **Decided 17 Nov:** Bhojpuri, Maithili, Bengali, Odia | Add Hindi as the fallback | Jharkhand farmers who speak none of the four still get an answer |
| Speech to text | **Decided 17 Nov:** Wispr Flow first; no commercial competitors (Sarvam and others) | **Wispr Flow for Hindi and Bengali. BHASHINI for Odia, Maithili and Bhojpuri, with IISc's RESPIN model as the Bhojpuri backup** | Fits the sponsor. Wispr itself says it uses different transcription engines for different languages, so routing by language is a normal pattern |
| Text to speech | Wispr Flow has none. Public options: IISc SYSPIN voices (Bengali, Bhojpuri, Maithili, Hindi), BHASHINI TTS, AI4Bharat Indic Parler-TTS | **SYSPIN for Bhojpuri, Maithili and Bengali. BHASHINI for Hindi and Odia** | Everything stays public, and SYSPIN gives Bhojpuri a native voice |
| The ask to Wispr | Stay quiet about the gaps; or name them | **Propose that Wispr adds Odia, Maithili and Bhojpuri, and offer our test clips and glossary as a starting benchmark** | Turns the gap into a contribution the judges can see |
| Fit with Activity 1 | Activity 1 framed a Bhojpuri "dialect-first" crop doctor | **Open the pitch with Bhojpuri and Maithili, then show Bengali and Odia running on the same pipeline** | Keeps the story consistent. Bhojpuri and Maithili are the unserved languages; Bengali and Odia show it scales |
| Jharkhand languages | Hindi only; add Santali, Khortha or Nagpuri | **Hindi for now, and name the others as next** | Honest about the gap without growing the build |
| Recorded lines | About 15 per language, or none | **Optional:** record only the greeting and the consent notice | Public voices now cover all five languages, but a human voice for the first words builds trust |
| Product name | Bol Kisan, or the alternatives from the Activity 1 tab | **Bol Kisan**, after checking how it sounds to Odia speakers | "Bol" means "speak" in Hindi, Bhojpuri, Maithili and Bengali; Odia uses a different word |
| Crops | Wheat, paddy, potato, mustard, tomato; or swap tomato for brinjal | **Paddy, wheat, potato, mustard, brinjal** | Paddy is shared by all four states; brinjal is common in Odisha and Bengal |
| Channel for the demo | WhatsApp test number only; web simulator only; both | **Both** | The 5 test recipients cover one farmer per language plus one spare. The simulator keeps the demo safe if WhatsApp setup stalls |
| LLM split | Sonnet for everything; Sonnet for diagnosis and Haiku for the rest | **Sonnet orchestrator, Haiku for intake, composing and safety review** | Lower cost and faster replies. Check Haiku's Odia and Maithili writing on the examples |
| Hosting | Local machine + ngrok; Render or Railway + Neon or Supabase Postgres | **ngrok to build, a hosted service for the demo** | The webhook needs public HTTPS. A small server can also host the SYSPIN voices |
| Follow-up after 24 hours | Free-form message (not allowed); utility template | **Utility template, one per language** | Meta only allows templates outside the 24-hour window. Each costs about ₹0.115–0.145 |
| How long to keep audio | 7, 30 or 90 days | **30 days** | Long enough for evals, short for privacy |

## Sources

**Claude Code**

- Memory (`CLAUDE.md`): https://code.claude.com/docs/en/memory
- Skills: https://code.claude.com/docs/en/skills
- Subagents: https://code.claude.com/docs/en/sub-agents
- Hooks: https://code.claude.com/docs/en/hooks-guide
- MCP (`.mcp.json`): https://code.claude.com/docs/en/mcp
- Settings and permissions: https://code.claude.com/docs/en/settings

**WhatsApp**

- WhatsApp Cloud API: https://developers.facebook.com/docs/whatsapp/cloud-api
- Media (supported audio types, download links): https://developers.facebook.com/docs/whatsapp/cloud-api/reference/media
- WhatsApp Business Solution Terms (AI provider rules): https://www.whatsapp.com/legal/business-solution-terms

**Speech**

- BHASHINI: https://bhashini.gov.in
- Bodhan AI Indic models (coverage and prices): https://www.analyticsvidhya.com/blog/2026/09/bodhan-ai-indic-models/
- Indic Parler-TTS: https://huggingface.co/ai4bharat/indic-parler-tts
- Sarvam AI (Saaras, Bulbul): https://www.sarvam.ai
- Wispr Flow API: https://platform-api.wisprflow.ai

**Agriculture data**

- PPQS / CIB&RC (major uses, registrations): https://ppqs.gov.in
- Banned, refused and restricted pesticides, Aug 2025 update: https://www.global-agriculture.com/crop-protection/india-pesticide-ban-list-2025-complete-details-of-banned-restricted-and-refused-agrochemicals/
- APEDA banned pesticides list: https://farmerconnect.apeda.gov.in/Home/BannedPesticides
- RPCAU Pusa package of practices (example): https://www.rpcau.ac.in/wp-content/uploads/2024/02/Tuber-Crops-कंदीय-फसलें.pdf
- ICAR-CRIDA contingency plan, Bhojpur district: https://www.icar-crida.res.in/CP/Bihar/BR14\_Bhojpur\_28.12.2013.pdf
- IMD Agromet Advisory Services: https://mausam.imd.gov.in/imd\_latest/contents/agromet/kalp/voices.pdf

**Privacy**

- DPDP Rules 2025 phased timeline: https://taxguru.in/?p=1064181

**Added for the four-language scope**

- Sarvam Bulbul v3 languages (includes Bengali and Odia): https://docs.sarvam.ai/api-reference-docs/getting-started/models/bulbul
- Krushi Samruddhi Helpline, formerly Ama Krushi (Odisha): https://precisiondev.org/project/ama-krushi/
- Krishikatha weekly voice advisories (West Bengal): https://wbadmip.wb.gov.in/documents/Krishikatha\_Brochure\_2022.pdf
- Matir Katha guidelines (West Bengal): https://wbxpress.com/matir-katha-guidelines/
- OUAT district agro-advisory bulletin, example: https://ouat.ac.in/wp-content/uploads/2025/12/Khordha\_IAAS\_English\_12.12.2025\_50\_99\_.pdf
- Birsa Agricultural University, organic package of practices for Jharkhand: https://krishi.icar.gov.in/jspui/handle/123456789/15316
- Bidhan Chandra Krishi Viswavidyalaya: https://bckv.edu.in
- ICAR-CRIDA contingency plan, Sundargarh (Odisha), example: https://www.icar-crida.res.in/CP/Orissa/OUAT,%20Bhubaneswar/Orissa%209-%20Sundargarh%2031.05.2011.pdf
- Speaker counts: Census of India 2011, language tables (mother tongue)

**Added for the Wispr-first speech stack**

- Wispr Flow dictation languages: https://docs.wisprflow.ai/articles/5949239711-speak-in-100-languages
- Wispr Flow language detection limits (Bengali must be selected): https://docs.wisprflow.ai/articles/3191899797-use-flow-with-multiple-languages
- Wispr Flow on using different engines per language: https://wisprflow.ai/post/supporting-languages
- IISc SYSPIN TTS models (Bhojpuri, Maithili, Bengali and more): https://github.com/labspire/Syspin
- IISc SPIRE Lab projects (SYSPIN with Bhashini AI Solutions): https://spire.ee.iisc.ac.in/src/sponsoredprojcts.php
- IISc RESPIN speech recognition models: https://huggingface.co/RESPIN
- BHASHINI pipeline API and ULCA onboarding (overview): https://ecorpit.com/ecorpit-indic-language-app-localization-service-india-2026/
- AI4Bharat IndicConformer on BHASHINI (22 languages, MIT licence): https://ecorpit.com/voicera-bhashini-multilingual-voice-agent-build-india-2026/
- Odisha and BHASHINI on Odia speech tools: https://www.outlookbusiness.com/amp/story/outlook-business-initiative/odishas-ai-and-semiconductor-initiatives-herald-a-new-era-in-industrial-development

The farmer statistics (advisory reach, Bhojpuri speakers, label reading, ASR error rates, Bharat-VISTAAR languages) come from the *Idea validation* and *Native-language barriers* tabs, which list their own sources.
