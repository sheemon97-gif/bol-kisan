"""Build data/passages.jsonl (verbatim text) for the database-free keyword search.

Reads every source in data/sources.yaml that has `text_file` and `pages`, takes those pages
from the extracted text (made with pdfplumber, one '=== PAGE n ===' marker per page),
cleans layout noise and splits long pages. Run: `uv run python -m app.rag.build_passages`.
"""

from __future__ import annotations

import json
import re

from app.config import DATA_DIR
from app.rag.sources import sources

MAX_CHARS = 1400
NOISE = [
    re.compile(r"^\s*INTEGRATED PEST MANAGEMENT PACKAGE FOR RICE\s*$"),
    re.compile(r"^\s*AESA BASED IPM.*$", re.IGNORECASE),
    re.compile(r"^\s*\d{1,3}\s*$"),  # page numbers
    re.compile(r"https?://\S+"),
    re.compile(r"^\s*\d(\.\s*\d)*\.?\s*$"),  # image captions like '1. 2. 3.'
]


def parse_pages(spec: str) -> list[int]:
    """'10-12,18-28,30' -> [10, 11, 12, 18, ..., 28, 30]"""
    out: list[int] = []
    for part in str(spec).split(","):
        a, _, b = part.strip().partition("-")
        out += list(range(int(a), int(b or a) + 1))
    return out


def read_pages(path) -> dict[int, str]:
    pages, cur, buf = {}, None, []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^=== PAGE (\d+) ===$", line)
        if m:
            if cur is not None:
                pages[cur] = "\n".join(buf)
            cur, buf = int(m.group(1)), []
        else:
            buf.append(line)
    if cur is not None:
        pages[cur] = "\n".join(buf)
    return pages


def clean(text: str) -> str:
    lines = []
    for ln in text.replace("(cid:121)", "•").replace("", "•").splitlines():
        if any(rx.search(ln) for rx in NOISE[:2] + NOISE[2:3] + NOISE[4:]):
            continue
        ln = NOISE[3].sub("", ln).strip()
        if ln:
            lines.append(ln)
    return "\n".join(lines)


def split(text: str) -> list[str]:
    chunks, cur = [], ""
    for ln in text.splitlines():
        if len(cur) + len(ln) > MAX_CHARS and cur:
            chunks.append(cur)
            cur = ""
        cur = f"{cur}\n{ln}" if cur else ln
    if cur.strip():
        chunks.append(cur)
    return [c for c in chunks if len(c) > 120]


def main() -> None:
    out = DATA_DIR / "passages.jsonl"
    n = 0
    with out.open("w", encoding="utf-8") as f:
        for sid, src in sources().items():
            if not (src.get("text_file") and src.get("pages")):
                continue
            pages = read_pages(DATA_DIR / src["text_file"])
            for pno in parse_pages(src["pages"]):
                for i, chunk in enumerate(split(clean(pages.get(pno, "")))):
                    f.write(
                        json.dumps(
                            {
                                "id": f"{sid}:p{pno}:{i}",
                                "source_id": sid,
                                "page": pno,
                                "crop": src.get("crop") or "all",
                                "pest_or_disease": "",
                                "state": src.get("state") or "",
                                "language": src.get("language", "en"),
                                "text": chunk,
                                "gloss_en": "",
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    n += 1
    print(f"wrote {n} passages to {out}")


if __name__ == "__main__":
    main()
