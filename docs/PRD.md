# PRD: Bol Kisan POC v0.1

Source of truth for how the bot behaves. Scope and acceptance targets: `../POC_REQUIREMENTS.md`.

## Users and languages
Smallholder farmers in Bihar and Jharkhand (Hindi) and West Bengal (Bengali). Bhojpuri is planned for v1. Many read little but already send voice notes. Speech mixes in Hindi and English input words (urea, DAP, brand names).

| Code | Language | Script on card | State used for documents |
|---|---|---|---|
| `bn` | Bengali | Bengali | West Bengal |
| `hi` | Hindi | Devanagari | Bihar |

## Voice flow (simulator)
1. **Choose language**: two buttons (हिन्दी / বাংলা).
2. **Consent**: the consent line is shown and spoken. "हाँ / হ্যাঁ" or tapping Yes continues. No → nothing is stored.
3. **Problem**: the farmer records a voice note (1 s – 3 min) or types.
4. **Transcribe**: a server-side Indic speech API (Hindi, Bengali, Odia), with the saved language passed explicitly; Hindi and Bengali fall back to Chrome's speech recognition if it is unavailable. Confidence < 0.6 → denoise, retry once → otherwise "please re-record".
5. **Read-back**: Haiku extracts `{crop, plant_part, symptom, since_when, already_sprayed}` and reads crop + symptom + duration back, then asks "सही है?" / "ঠিক তো?". Yes → step 6. No → "which part is wrong?" (crop / symptom / since when), then only that fact is re-asked. After 2 misses → ask for a photo; skipping it escalates.
6. **Photo (optional)**: Sonnet vision → visible signs. Blurry → ask for a daylight close-up.
7. **Diagnose**: the Sonnet orchestrator uses `rag_search` and `check_pesticide`, and submits `{diagnosis, confidence, actions[], source_ids[]}`.
8. **Safety check (code)**: see `SAFETY.md`. Block → escalation.
9. **Reply**: spoken aloud by the Indic speech API voice, or the browser voice as the Hindi/Bengali fallback (about 60 s) plus a 4-line card: problem / what to do / dose per 15-litre tank + waiting period / source.

## Replies
- Card example (Hindi, illustrative only):
  - समस्या: धान में झुलसा (ब्लास्ट) के लक्षण
  - क्या करें: खेत में पानी बनाए रखें, यूरिया अभी न डालें
  - दवा: <from approved_uses row>
  - स्रोत: BAU Sabour, धान PoP
- Handover: the `escalate` line with KCC 1800-180-1551; the case is logged in `escalations`.

## Noise, accents, mixed language, misheard input
| Situation | Detect | Do |
|---|---|---|
| Wrong/other language | Script of typed text, or ASR language ID | Keep the saved language; after 2 notes in another language, ask to switch |
| Background noise | Confidence < 0.6 or very short text | Denoise + retry once, then `rerecord` |
| Misheard key fact | Always | Read back; re-ask only the wrong fact; 2 misses → photo or handover |
| Code-mixed input words | Always | Keep as said; brand → active ingredient via `approved_uses.brand_names` |
| Silent / very long | Duration < 1 s / > 180 s | `rerecord` / use first 180 s and say so |
| Photo with no voice | Message type | `ask_crop_for_photo` |
| Off-topic | Read-back `is_farming=false` | `off_topic` |
| Poisoning | Emergency word list | `emergency` (call 108) |
| Delete request | Delete phrase list | Wipe session + audit rows, `deleted` |
