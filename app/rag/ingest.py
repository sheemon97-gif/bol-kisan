"""Build the RAG index: `make ingest`.

1. Read data/sources.yaml, download each PDF to data/pdfs/.
2. Extract text with pdfplumber; Tesseract OCR (hin+ben+eng) for scanned pages.
3. Split by heading / paragraph into ~300-500 token chunks with small overlap.
4. Embed with BGE-M3 and upsert into the `chunks` table.

Sources with no date are skipped and reported. TODO: add an English gloss per chunk
(cheap Haiku call) for Bengali/Hindi documents if native-script search is weak.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import httpx

from app.config import DATA_DIR, env
from app.rag.search import embed
from app.rag.sources import sources

PDF_DIR = DATA_DIR / "pdfs"
TARGET_CHARS = 1600  # ~400 tokens
OVERLAP_CHARS = 200


def download(src: dict) -> Path:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    path = PDF_DIR / f"{src['id']}.pdf"
    if not path.exists():
        r = httpx.get(src["url"], timeout=120, follow_redirects=True)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def extract_pages(path: Path) -> list[str]:
    import pdfplumber

    pages = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            if len(text.strip()) < 50:  # scanned page
                try:
                    import pytesseract

                    img = page.to_image(resolution=300).original
                    text = pytesseract.image_to_string(img, lang="hin+ben+eng")
                except Exception as e:  # noqa: BLE001
                    print(f"  OCR failed on page {page.page_number}: {e}", file=sys.stderr)
            pages.append(text)
    return pages


def chunk(text: str) -> list[str]:
    paras = [
        p.strip() for p in re.split(r"\n\s*\n|\n(?=[A-Z0-9ऀ-৿][^\n]{0,60}\n)", text) if p.strip()
    ]
    out, cur = [], ""
    for p in paras:
        if len(cur) + len(p) > TARGET_CHARS and cur:
            out.append(cur)
            cur = cur[-OVERLAP_CHARS:]
        cur = f"{cur}\n{p}".strip()
    if cur:
        out.append(cur)
    return out


def main() -> None:
    import psycopg
    from pgvector.psycopg import register_vector

    url = env("DATABASE_URL")
    if url is None:
        sys.exit(
            "DATABASE_URL not set: make ingest needs Postgres (see docker compose --profile db)"
        )
    conn = psycopg.connect(url)
    register_vector(conn)
    for sid, src in sources().items():
        if not src.get("date"):
            print(f"SKIP {sid}: no date (flagged)")
            continue
        if not src.get("url"):
            print(f"SKIP {sid}: no url")
            continue
        print(f"ingest {sid}")
        pages = extract_pages(download(src))
        rows = []
        for pno, text in enumerate(pages, start=1):
            for n, c in enumerate(chunk(text)):
                rows.append((f"{sid}:p{pno}:{n}", pno, c))
        if not rows:
            continue
        vectors = embed([r[2] for r in rows])
        import numpy as np

        with conn:
            conn.execute("DELETE FROM chunks WHERE source_id = %s", (sid,))
            for (cid, pno, text), v in zip(rows, vectors):
                conn.execute(
                    "INSERT INTO chunks (id, source_id, publisher, doc_date, crop, state, language,"
                    " page, url, valid_until, text, embedding)"
                    " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (
                        cid,
                        sid,
                        src.get("publisher"),
                        src.get("date"),
                        src.get("crop"),
                        src.get("state"),
                        src.get("language"),
                        pno,
                        src.get("url"),
                        src.get("valid_until"),
                        text,
                        np.array(v),
                    ),
                )
        print(f"  {len(rows)} chunks")


if __name__ == "__main__":
    main()
