# Bol Kisan: POC v0.1

A voice crop doctor for smallholder farmers in **Hindi, Bengali and Odia**, demoed through a WhatsApp-style web simulator. The farmer speaks or types a paddy or wheat problem. The bot reads the key facts back, can look at a photo, then replies with a short voice note and a 4-line card in the farmer's script. Every action is cited to a government source, doses come only from an approved-use table, banned products are blocked in code, and anything uncertain is sent to the Kisan Call Centre (1800-180-1551).

- Pitch deck (architecture, 12 landscape slides): [docs/architecture/Bol_Kisan_Architecture.pdf](docs/architecture/Bol_Kisan_Architecture.pdf)
- Scope: [POC_REQUIREMENTS.md](POC_REQUIREMENTS.md) · Behaviour: [docs/PRD.md](docs/PRD.md) · Design: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · Guardrails: [docs/SAFETY.md](docs/SAFETY.md)

## Run it

```bash
docker compose up --build
```

Open **http://localhost:8000**. No `.env` file and no keys are needed: the main screen (language choice inside the phone frame) loads, and anything that needs a key shows **"🔑 Key not set"** in the chat when you use it.

**Try it without a key:** after you pick a language, the chat offers sample problems. Tapping one replays a full conversation (read-back, photo step, answer card, voice note, follow-up) that was recorded earlier from the live app and is labelled **"📋 Recorded sample (key not set)"**. The recordings hold bot replies only, no keys (`data/samples.json`, made with `python -m scripts.record_samples`).

Without Docker: `uv sync && make dev` (needs Python 3.12, [uv](https://docs.astral.sh/uv/) and `ffmpeg`).

## Environment variables and API keys

All variables are optional and listed with placeholder values in [.env.example](.env.example). To add real keys, run `cp .env.example .env` and replace the `replace-me` values **in `.env` only**. Never commit `.env`. Empty or `replace-me` values count as not set.

| Variable | What it turns on | Without it |
|---|---|---|
| `ANTHROPIC_API_KEY` | Read-back, photo check, diagnosis and the reply (Claude Sonnet 5.5 and Haiku 5.5) | Language choice works; live answers are off and the chat offers recorded samples instead |
| `WISPR_API_KEY` | Server speech-to-text for Hindi and Bengali (Wispr Flow) | The page uses Chrome's own speech recognition for Hindi and Bengali |
| `ODIA_VOICE_API_KEY` | Odia speech-to-text and Odia voice replies (an Indic speech API) | Odia works by typing; replies are shown as text |
| `DATABASE_URL` | Postgres + pgvector search, audit and escalation tables (`docker compose --profile db up`) | Keyword search over `data/passages.jsonl`; logs go to `var/*.jsonl` |
| `BOLKISAN_SPEECH_MODE` | `mock` = typed text only, no speech services | Normal speech routing |
| `BOLKISAN_ALLOW_UNVERIFIED` | `1` = also use approved-use rows not yet marked `verified=yes` (local demo only) | Only verified rows are used; otherwise the bot escalates |
| `BOLKISAN_SONNET_MODEL`, `BOLKISAN_HAIKU_MODEL` | Override the model IDs | `claude-sonnet-5-5`, `claude-haiku-5-5` |
| `WISPR_API_URL` | Override the Wispr Flow endpoint | The public endpoint |
| `SYSPIN_TTS_URL` | A self-hosted IISc SYSPIN voice server | The browser voice (hi-IN, bn-IN) |

## Try it

1. Open http://localhost:8000 in Chrome and pick हिन्दी, বাংলা or ଓଡ଼ିଆ.
2. Tap the mic or type a problem, e.g. "धान के पत्तों पर भूरे धब्बे हैं, पाँच दिन से" ("brown spots on the paddy leaves for five days").
3. Confirm the read-back, then take a photo, upload one, or skip.
4. Read the card, play the voice note, then choose "👍 Okay" or "➕ Add more details".

## Developer commands

| Command | What it does |
|---|---|
| `make dev` | Run the API + simulator on http://localhost:8000 |
| `make test` | Run the tests (pytest) |
| `make db` | Start Postgres + pgvector and apply `db/schema.sql` |
| `make ingest` | Build the Postgres search index from `data/sources.yaml` (installs the `pdf` and `embeddings` extras) |
| `make eval` | Run `evals/golden_qa.jsonl` and report misses per language |

## Project layout

- `app/main.py`: routes · `app/pipeline.py`: the conversation step machine (channel-agnostic)
- `app/agents/`: read-back, vision, orchestrator (the only one that calls tools), safety (plain code), composer, escalation
- `app/speech/`: speech-to-text and text-to-speech adapters routed by `config/languages.yaml`; ffmpeg in `convert.py`
- `app/rag/`: ingestion and search · `app/safety_data.py`: approved-use and banned tables from `data/*.csv`
- `config/lines.yaml`: fixed lines per language · `glossary/agri_terms.csv`: local farming terms
- `static/index.html`: the WhatsApp-style simulator in an iPhone frame

## Known limits of the prototype

- Knowledge is two national pest-management guides (87 passages); state agricultural university guides are planned.
- The approved-use table (11 rows) still needs checking against the CIB&RC source before real use.
- Odia, Bengali and Hindi lines should be reviewed by native speakers.
- The channel is a web simulator; WhatsApp is planned for v1.
