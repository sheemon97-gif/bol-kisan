"""Session state (in memory for the POC) and the audit / escalation sinks.

Audit and escalations go to Postgres when DATABASE_URL is set and reachable,
otherwise to var/*.jsonl so the demo still runs on a laptop.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app import config
from app.config import VAR_DIR
from app.models import Slots, VisionResult

log = logging.getLogger(__name__)


@dataclass
class Session:
    id: str
    farmer_hash: str
    language: str | None = None
    consent: bool = False
    step: str = "choose_language"
    slots: Slots = field(default_factory=Slots)
    crop_key: str = "unknown"
    transcript: str = ""
    misses: int = 0
    focus_slot: str | None = None
    other_lang_streak: int = 0
    other_lang: str | None = None
    vision: VisionResult | None = None
    clarify_text: str = ""  # a too-vague first message, kept while we ask for crop and signs
    banned_asked: list[str] = field(default_factory=list)  # banned products the farmer named

    def reset_case(self) -> None:
        self.clarify_text = ""
        self.banned_asked = []
        self.slots = Slots()
        self.crop_key = "unknown"
        self.transcript = ""
        self.misses = 0
        self.focus_slot = None
        self.vision = None


def farmer_hash(raw_id: str) -> str:
    return hashlib.sha256(raw_id.encode()).hexdigest()[:24]


class SessionStore:
    def __init__(self) -> None:
        self._s: dict[str, Session] = {}
        self._lock = threading.Lock()

    def get(self, session_id: str) -> Session:
        with self._lock:
            if session_id not in self._s:
                self._s[session_id] = Session(id=session_id, farmer_hash=farmer_hash(session_id))
            return self._s[session_id]

    def delete(self, session_id: str) -> None:
        with self._lock:
            self._s.pop(session_id, None)


sessions = SessionStore()


# ---------- audit / escalation sinks ----------


def _db():
    url = config.env("DATABASE_URL")
    if not url:
        return None
    try:
        import psycopg

        return psycopg.connect(url, connect_timeout=3)
    except Exception as e:  # noqa: BLE001 - fall back to jsonl
        log.warning("DB unavailable, using jsonl: %s", e)
        return None


def _jsonl(name: str, row: dict) -> None:
    VAR_DIR.mkdir(exist_ok=True)
    with (VAR_DIR / f"{name}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def write_audit(row: dict) -> None:
    row = {"created_at": datetime.now(UTC).isoformat(), **row}
    conn = _db()
    if conn is None:
        return _jsonl("audit", row)
    with conn:
        conn.execute(
            "INSERT INTO audit (farmer_hash, language, transcript, slots, diagnosis, verdict,"
            " source_ids, models) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                row["farmer_hash"],
                row.get("language"),
                row.get("transcript"),
                json.dumps(row.get("slots")),
                json.dumps(row.get("diagnosis")),
                json.dumps(row.get("verdict")),
                row.get("source_ids") or [],
                json.dumps(row.get("models")),
            ),
        )


def write_escalation(row: dict) -> None:
    row = {"created_at": datetime.now(UTC).isoformat(), **row}
    conn = _db()
    if conn is None:
        return _jsonl("escalations", row)
    with conn:
        conn.execute(
            "INSERT INTO escalations (farmer_hash, language, reason, case_data)"
            " VALUES (%s,%s,%s,%s)",
            (
                row["farmer_hash"],
                row.get("language"),
                row.get("reason"),
                json.dumps(row.get("case_data"), default=str),
            ),
        )


def delete_farmer(fhash: str) -> None:
    """DPDP delete: remove every audit/escalation row for this farmer."""
    conn = _db()
    if conn is not None:
        with conn:
            conn.execute("DELETE FROM audit WHERE farmer_hash = %s", (fhash,))
            conn.execute("DELETE FROM escalations WHERE farmer_hash = %s", (fhash,))
    for name in ("audit", "escalations"):
        path = VAR_DIR / f"{name}.jsonl"
        if not path.exists():
            continue
        kept = [
            ln
            for ln in path.read_text(encoding="utf-8").splitlines()
            if ln and json.loads(ln).get("farmer_hash") != fhash
        ]
        path.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
