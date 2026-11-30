---
name: indic-voice-pipeline
description: Use when changing speech-to-text, text-to-speech, audio conversion or language routing in app/speech/ or config/languages.yaml (Wispr Flow, browser voice, IISc SYSPIN, ffmpeg).
---

# Indic voice pipeline

## Routing
- `config/languages.yaml` names the ASR and TTS provider per language plus a `fallback`. Code must never hard-code a provider per language.
- Every ASR adapter returns `ASRResult(text, language, confidence)`. If a provider gives no confidence, use the heuristic in `app/speech/asr.py` (empty or very short text → low).
- Wispr Flow cannot detect Bengali by itself: **always pass the saved language**.
- `BOLKISAN_SPEECH_MODE=mock` swaps every provider for mock (no network).

## Thresholds (from the PRD)
- Confidence < 0.6 → denoise and retry once → otherwise play `rerecord`.
- Audio < 1 s → `rerecord`. Audio > 180 s → use the first 180 s and send `too_long`.

## Audio commands (see `scripts/convert.sh`)
- Browser/WhatsApp input → 16 kHz mono wav: `ffmpeg -y -i in -ac 1 -ar 16000 -t 180 out.wav`
- Denoise retry: add `-af afftdn=nf=-25,highpass=f=100,lowpass=f=7000`
- Duration: `ffprobe -v error -show_entries format=duration -of csv=p=0 in`
- Reply for WhatsApp (v1): `ffmpeg -i reply.wav -ac 1 -c:a libopus -b:a 24k reply.ogg`

## Wispr Flow (speech-to-text, hi and bn)
- `POST https://platform-api.wisprflow.ai/api/v1/dash/api`, header `Authorization: Bearer <WISPR_API_KEY>`.
- JSON body: `audio` (base64 16 kHz wav, ≤ 25 MB / 6 min), `language: ["hi"]` (one entry forces that language), optional `context.dictionary_context` (we send glossary words).
- Response: `text`, `detected_language`, `total_time`. **No confidence**: the adapter estimates it and lowers it when `detected_language` differs from the saved language.
- The docs' OpenAPI schema still shows a legacy `properties.language` string form; the adapter retries with it once on 400/422.
- Docs: https://api-docs.wisprflow.ai

## Browser fallback (no Wispr key)
- `/sim/status` returns `voice_mode: "browser"` when Wispr is not usable (no key, mock mode or no ffmpeg). The simulator then uses Chrome's `webkitSpeechRecognition` with the farmer's bcp47 (returned as `bcp47` by `/sim/message`) and sends the words as `kind: "text"`.
- Chrome only, needs internet, and Chrome sends the audio to Google: the consent line says an outside service turns speech into text.
- No server-side confidence or denoise retry on this path; the read-back step catches mishearings.

## Text-to-speech
- Default `browser`: the pipeline sends `{"kind": "speak", "text", "bcp47"}` and the simulator uses `speechSynthesis` with hi-IN / bn-IN. Check the demo machine has both voices (Chrome on macOS: "Lekha" for Hindi).
- Optional `syspin`: self-hosted server at `SYSPIN_TTS_URL`, `POST /synthesize` → wav.

## Day-1 checks
- Run every clip in `evals/audio/<lang>/` through Wispr Flow and note misheard crop/symptom words in `evals/asr_benchmark.md`; add them to the glossary.
- Confirm `hi` and `bn` are accepted `language` values (the docs only show `en`, `es`).
