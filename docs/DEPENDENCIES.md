# Dependencies for the voice demo (Hindi + Bengali)

Status as of 28 Nov 2026 on the dev Mac (Apple M1, 8 GB RAM).

**Hackathon rule:** no working keys are needed. `docker compose up` must start the app and show the main screen without a `.env`; a feature that needs a key shows "key not set". The keys below turn features on; they are not needed to run the app. Open http://localhost:8000/sim/status to see what the running server is missing.

## A. Blockers: the voice demo does not work without these

| # | Dependency | Why it is needed | Status | Who / how |
|---|---|---|---|---|
| A1 | **Wispr Flow API key** (`WISPR_API_KEY` in `.env`) | Turns the farmer's Hindi or Bengali voice note into text on the server. **Optional now:** without it the simulator uses Chrome's built-in speech recognition (hi-IN / bn-IN, needs internet, audio goes to Google). The hackathon team gives no keys and allows any speech-to-text. | ⚪ Optional | **Team.** Wispr's API is exclusive access: email enterprise@wisprflow.ai to get the org approved, then platform.wisprflow.ai → API Keys → Create. The key is shown once. |
| A2 | **Anthropic API key** (`ANTHROPIC_API_KEY` in `.env`) | Every "thinking" step: extracting crop and symptom for the read-back (Haiku), reading photos and diagnosing (Sonnet), writing the reply (Haiku). Without it even typed messages escalate. | ❌ Missing | **Team.** console.anthropic.com → API keys. Add billing credit. |
| A3 | **ffmpeg** | Converts the browser recording (webm/opus) into the 16 kHz wav Wispr requires; measures length; denoises before a retry. | ✅ Installed | Done (`brew install ffmpeg`). |
| A4 | **Browser voices** (Hindi "Lekha", Bengali "Piya") | Wispr only does speech-to-text, so the bot's spoken replies come from the browser's built-in voices. | ✅ Present on this Mac | Check again on the demo laptop. Use **Chrome**. |
| A5 | **Chrome with mic permission, on `localhost` or HTTPS** | Browsers only allow the microphone on localhost or HTTPS sites. The in-app preview pane in Claude blocks the mic. | ✅ for local demo | Test at http://localhost:8000 in Chrome. A shared demo URL needs HTTPS hosting (C3). |

## B. Needed for real, cited answers (otherwise every diagnosis goes to the KCC helpline)

| # | Dependency | Why it is needed | Status |
|---|---|---|---|
| B1 | **`data/approved_uses.csv`** (CIB&RC major uses, 30.09.2026) | The only place a pesticide name or dose may come from | ✅ 11 rows drafted with page refs. ⚠️ **Agronomist must verify** each row and set `verified=yes`; until then the bot gives cultural/IPM advice only |
| B2 | **`data/banned_pesticides.csv`** (PPQS, 31.10.2026) | Blocks banned and restricted products in code | ✅ 93 rows from the official list |
| B3 | **Crop-guide text** | Every action must cite a source | ✅ NIPHM/DPPQS IPM packages for rice and wheat (87 passages). State university PoPs (BAU Sabour, BCKV) not found online; add if the team gets copies |
| B4 | **Search** | Finds the passages to cite | ✅ Keyword (BM25) search over `data/passages.jsonl`, no database needed. Postgres + vector search remain optional |

## C. Needed for a good demo (not blockers)

| # | Dependency | Why | Who |
|---|---|---|---|
| C1 | **10 recorded clips per language** + rows in `evals/golden_qa.jsonl` | Proves the read-back gets crop + symptom right in ≥ 8/10; finds words Wispr mishears (add them to the glossary). | Team: native speakers, real farm-like noise. |
| C2 | **Native-speaker review** of `config/lines.yaml`, the glossary and the reply examples | The fixed lines are drafts. | Team. |
| C3 | **HTTPS hosting** (Render/Railway) | Only if judges open the demo on their own phones. | Claude can set it up once keys exist. |
| C4 | **Confirm Wispr accepts `hi` and `bn`** | The docs only show `en`/`es` as examples. | First test call once A1 exists. |

## Software already installed
Python 3.13, `uv`, FastAPI, Anthropic SDK, httpx, pydantic, psycopg, pytest (via `uv sync`), ffmpeg 8.

## Not needed any more
BHASHINI keys, IISc SYSPIN/RESPIN models, Docker Desktop, the 2 GB embedding model (optional later).
