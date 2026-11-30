---
name: regional-response-style
description: Use when writing or changing how replies sound in Bhojpuri, Bengali or Hindi - config/lines.yaml, the composer/readback prompts, or examples/*.md.
---

# Regional response style

- Short sentences, one idea each. Spoken reply about 60 seconds (≈ 120–150 words).
- Address the farmer respectfully: Bhojpuri "रउआ/राउर", Bengali "আপনি", Hindi "आप".
- Keep input words the farmer used (urea, DAP, brand names) in Roman or as they said them.
- Local units: per 15-litre tank, per bigha or katha (Bihar), per bigha (Bengal), per acre.
- Order: what the problem is → what to do now without chemicals → chemical (only if approved) with dose line → when to call for help.
- Text card is 4 lines: problem / what to do / dose per tank + waiting period / source.
- Script: Bhojpuri and Hindi in Devanagari, Bengali in Bengali script. Never Roman on the card.
- Do not translate word-for-word from Hindi into Bhojpuri; use Bhojpuri verb forms (बा, बानी, कइल, गइल).

Each `examples/<lang>.md` holds 10 good and 5 bad replies, reviewed by a native speaker. The composer prompt loads the file for the farmer's language as few-shot examples.
