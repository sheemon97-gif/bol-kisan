"""Escalation: log the case for a KVK reviewer and give the farmer the KCC number."""

from __future__ import annotations

from app import config, store


def escalate(session: store.Session, reason: str, extra: dict | None = None) -> str:
    store.write_escalation(
        {
            "farmer_hash": session.farmer_hash,
            "language": session.language,
            "reason": reason,
            "case_data": {
                "slots": session.slots.model_dump(),
                "transcript": session.transcript,
                "vision": session.vision.model_dump() if session.vision else None,
                **(extra or {}),
            },
        }
    )
    return config.line(session.language or "hi", "escalate")
