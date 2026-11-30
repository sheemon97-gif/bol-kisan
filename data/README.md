# Data files

Everything here comes from official Government of India documents. Never type doses or bans from memory.

| File | Source | Status |
|---|---|---|
| `banned_pesticides.csv` | PPQS list of banned, refused and restricted pesticides, **updated 31.10.2026** | 93 rows transcribed. Restricted products are treated as never-suggest. Crop-specific bans keep their crop list (`a|b`), Trifluralin is `except:wheat` |
| `approved_uses.csv` | CIB&RC *Major Uses of Pesticides*, **up to 30.09.2026** (fungicides and insecticides) | 11 paddy/wheat rows with the source page. **All `verified=no`**: an agronomist must check each row against the PDF page and set `verified=yes`. Unverified rows are never used unless `BOLKISAN_ALLOW_UNVERIFIED=1` (local testing only) |
| `passages.jsonl` | NIPHM/DPPQS IPM packages for rice and wheat (2014) | 87 verbatim passages. Rebuild with `uv run python -m app.rag.build_passages` |
| `sources.yaml` | Index of the above, with URLs, dates and the pages used | |
| `pdfs/text/` | pdfplumber text of each PDF (with page markers) | Committed so passages can be rebuilt |
| `pdfs/raw/` | The original PDFs | Not committed; re-download from the URLs in `sources.yaml` |

## approved_uses.csv columns
`formulation_per_ha` and `water_l_per_ha` are copied as printed (ranges like `300-400`). Code converts to one 15-litre tank using the largest water volume (the most dilute, conservative mix): tank dose = product ÷ water × 15. `pest` is a `|` list of names for the same pest. Where the PDF prints `gm` for a liquid (EC, SL, L), the row uses `ml` and says so in `note`.

## Still missing
State university packages of practices (BAU Sabour / RPCAU for Bihar, BCKV / UBKV for West Bengal) are not published as findable PDFs. If the team gets copies, add them to `sources.yaml` with `text_file` and `pages`.
