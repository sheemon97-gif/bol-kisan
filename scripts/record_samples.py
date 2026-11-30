"""Record sample conversations for the no-key demo: `uv run python -m scripts.record_samples`.

Runs each sample problem through the real pipeline (needs ANTHROPIC_API_KEY in your local
.env) and saves only the bot's replies to data/samples.json. No keys, audio or session data are
written. Speech mode is forced to mock so voice replies are stored as text for the browser voice.
When no key is set, the simulator offers these as clearly labelled recorded samples.
"""

from __future__ import annotations

import json
import os
import sys

os.environ["BOLKISAN_SPEECH_MODE"] = "mock"  # before app imports: replies as text, no TTS calls

from app import config  # noqa: E402
from app.pipeline import Incoming, handle  # noqa: E402

OUT = config.DATA_DIR / "samples.json"

# (id, language, problem as the farmer would type it)
SAMPLES = [
    ("hi-paddy-blast", "hi", "धान के पत्तों पर आँख जैसे भूरे धब्बे हैं, बीच में सफेद, पाँच दिन से"),
    ("hi-wheat-rust", "hi", "गेहूँ के पत्तों पर पीली धारियाँ हैं, छूने पर पीला पाउडर लगता है, एक हफ्ते से"),
    ("bn-paddy-bph", "bn", "ধানের গোড়ায় বাদামি পোকা ভর্তি, গাছ গোল হয়ে শুকিয়ে যাচ্ছে, চার দিন ধরে"),
    ("bn-wheat-aphid", "bn", "গমের শিষে আর পাতায় ছোট সবুজ পোকা দলবেঁধে বসে আছে, এক সপ্তাহ ধরে"),
    ("or-paddy-stemborer", "or", "ଧାନ ଗଛର ମଝି ପତ୍ର ଶୁଖି ଯାଉଛି, ଟାଣିଲେ ସହଜରେ ବାହାରି ଆସୁଛି, ଗୋଟିଏ ସପ୍ତାହ ହେଲା"),
    ("or-paddy-sheath", "or", "ଧାନ ଗଛର ଖୋଳ ଉପରେ ସାପ ଚମ ଭଳି ଧୂସର ଦାଗ, ପାଣି ପାଖରୁ ଉପରକୁ ବଢୁଛି, ଦଶ ଦିନ ହେଲା"),
]

# After the problem: confirm the read-back, skip the photo, say the answer is okay.
FOLLOW_UPS = [
    ("choice", "yes", "yes"),
    ("choice", "photo:skip", "skip"),
    ("choice", "after:ok", "ok"),
]
KEEP = {"text", "speak", "card", "choices"}


def _clean(items: list[dict]) -> list[dict]:
    out = []
    for m in items:
        if m.get("kind") not in KEEP:
            continue  # never store audio
        m = dict(m)
        if m["kind"] == "choices":
            m["choices"] = [{"id": c["id"], "label": c["label"]} for c in m["choices"]]
        out.append(m)
    return out


def record(sid: str, lang: str, problem: str) -> dict:
    session = f"sample-{sid}"
    handle(session, Incoming(kind="choice", text=f"lang:{lang}"))
    turns = [
        {"farmer": problem, "bot": _clean(handle(session, Incoming(kind="text", text=problem)))}
    ]
    for kind, text, label in FOLLOW_UPS:
        prev = turns[-1]["bot"]
        ids = [c["id"] for m in prev if m["kind"] == "choices" for c in m["choices"]]
        if text not in ids:
            break  # conversation took another path (e.g. escalation): stop here
        turns.append(
            {
                "farmer": config.label(lang, label),
                "choice": text,
                "bot": _clean(handle(session, Incoming(kind=kind, text=text))),
            }
        )
    return {"id": sid, "language": lang, "problem": problem, "turns": turns}


def main() -> None:
    if not config.key_set("ANTHROPIC_API_KEY"):
        sys.exit(
            "ANTHROPIC_API_KEY is not set in .env: samples are recorded from the live pipeline"
        )
    samples = []
    for sid, lang, problem in SAMPLES:
        rec = record(sid, lang, problem)
        has_card = any(m["kind"] == "card" for t in rec["turns"] for m in t["bot"])
        print(f"{sid}: {len(rec['turns'])} turns, card={'yes' if has_card else 'no'}")
        samples.append(rec)
    OUT.write_text(json.dumps(samples, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
