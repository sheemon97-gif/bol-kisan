"""Approved-use and banned tables. Doses come ONLY from here.

Loaded from CSV for the POC (data/approved_uses.csv, data/banned_pesticides.csv).
Fill both files from the official CIB&RC / PPQS sources, never from memory.

Approved-use rows are only used once a person has checked them against the source
(`verified` = yes). BOLKISAN_ALLOW_UNVERIFIED=1 lifts that for local testing only.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.config import DATA_DIR, env

TANK_LITRES = 15


def norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9ऀ-෿]+", " ", (s or "").lower()).strip()


@dataclass(frozen=True)
class ApprovedUse:
    crop: str
    pest: str
    product: str
    active_ingredient: str
    brand_names: tuple[str, ...]
    formulation_min: float  # product per hectare, as printed by CIB&RC
    formulation_max: float
    dose_unit: str  # ml | g
    water_min: float  # litres of water per hectare
    water_max: float
    waiting_period_days: int
    source_id: str
    verified: bool = False

    def names(self) -> set[str]:
        return {norm(self.product), norm(self.active_ingredient), *map(norm, self.brand_names)} - {
            ""
        }

    def ingredient_names(self) -> set[str]:
        """Names a person would say aloud: no formulation such as '75% WP'."""
        return {norm(self.active_ingredient), *map(norm, self.brand_names)} - {""}


@dataclass(frozen=True)
class Banned:
    name: str
    status: str  # banned | withdrawn | refused | restricted | crop_ban
    crop_scope: str  # blank = all crops; "a|b" = only these crops; "except:wheat" = all but these
    note: str
    aliases: tuple[str, ...] = ()

    def names(self) -> set[str]:
        return {norm(self.name), *map(norm, self.aliases)} - {""}

    def applies_to(self, crop: str) -> bool:
        scope = (self.crop_scope or "").strip().lower()
        if not scope:
            return True
        c = norm(crop)
        if scope.startswith("except:"):
            return c not in {norm(x) for x in scope[7:].split("|")}
        return c in {norm(x) for x in scope.split("|")}


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]


def _range(text: str) -> tuple[float, float]:
    """'300-400' -> (300, 400); '500' -> (500, 500)"""
    parts = [float(x) for x in re.split(r"\s*[-–]\s*", text.strip()) if x]
    return parts[0], parts[-1]


@lru_cache
def approved_uses(path: Path | None = None) -> tuple[ApprovedUse, ...]:
    rows = _read(path or DATA_DIR / "approved_uses.csv")
    return tuple(
        ApprovedUse(
            crop=norm(r["crop"]),
            pest=r["pest"].strip().lower(),
            product=r["product"].strip(),
            active_ingredient=r["active_ingredient"].strip(),
            brand_names=tuple(
                b.strip() for b in (r.get("brand_names") or "").split("|") if b.strip()
            ),
            formulation_min=_range(r["formulation_per_ha"])[0],
            formulation_max=_range(r["formulation_per_ha"])[1],
            dose_unit=r["unit"].strip(),
            water_min=_range(r["water_l_per_ha"])[0],
            water_max=_range(r["water_l_per_ha"])[1],
            waiting_period_days=int(r["waiting_period_days"]),
            source_id=r["source_id"].strip(),
            verified=(r.get("verified") or "").strip().lower() == "yes",
        )
        for r in rows
    )


def allow_unverified() -> bool:
    return env("BOLKISAN_ALLOW_UNVERIFIED") == "1"


@lru_cache
def banned(path: Path | None = None) -> tuple[Banned, ...]:
    rows = _read(path or DATA_DIR / "banned_pesticides.csv")
    return tuple(
        Banned(
            name=r["name"].strip(),
            status=r["status"].strip(),
            crop_scope=(r.get("crop_scope") or "").strip(),
            note=(r.get("note") or "").strip(),
            aliases=tuple(a.strip() for a in (r.get("aliases") or "").split("|") if a.strip()),
        )
        for r in rows
    )


def _pest_match(row_pests: str, pest: str) -> bool:
    """row_pests is a '|' list of names for the same pest/disease, e.g. 'blast|neck blast'."""
    b = norm(pest)
    if not b:
        return False
    return any(a and (a == b or a in b or b in a) for a in map(norm, row_pests.split("|")))


def find_approved(
    crop: str, pest: str, product: str | None = None, table: tuple[ApprovedUse, ...] | None = None
) -> list[ApprovedUse]:
    table = approved_uses() if table is None else table
    out = [
        u
        for u in table
        if u.crop == norm(crop) and _pest_match(u.pest, pest) and (u.verified or allow_unverified())
    ]
    if product:
        p = norm(product)
        out = [u for u in out if any(p == n or p in n or n in p for n in u.names())]
    return out


def banned_hits(text: str, crop: str, table: tuple[Banned, ...] | None = None) -> list[Banned]:
    table = banned() if table is None else table
    t = f" {norm(text)} "
    return [b for b in table if b.applies_to(crop) and any(f" {n} " in t for n in b.names())]


def _fmt(v: float) -> str:
    v = round(v, 1)
    return str(int(v)) if v == int(v) else str(v)


def tank_dose(per_litre_min: float, per_litre_max: float | None = None) -> str:
    """Dose for one 15-litre knapsack tank, e.g. '9' or '9–12'."""
    lo = _fmt(per_litre_min * TANK_LITRES)
    hi = _fmt((per_litre_max if per_litre_max is not None else per_litre_min) * TANK_LITRES)
    return lo if lo == hi else f"{lo}–{hi}"


def tank_dose_for(row: ApprovedUse) -> str:
    """CIB&RC gives product per hectare in a water volume per hectare. Divide by the largest
    water volume (the most dilute mix, the conservative choice) to get a per-litre dose."""
    return tank_dose(row.formulation_min / row.water_max, row.formulation_max / row.water_max)
