"""The step machine. Channel-agnostic: the simulator (and later WhatsApp) call handle().

Steps: choose_language -> [consent, if ask_consent] -> awaiting_problem -> confirming <-> fixing
       -> photo_offer -> (diagnose) -> feedback [-> adding_context -> (diagnose)] -> done
"""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass, field

from app import config, llm, safety_data, samples, store
from app.agents import composer, escalation, intake, orchestrator, readback, safety, vision
from app.store import Session

log = logging.getLogger(__name__)

SLOT_KEYS = ("crop", "symptom", "since_when")
KEY_HELP = {
    "ANTHROPIC_API_KEY": "Answers are turned off.",
    "WISPR_API_KEY": "Voice input is turned off; type the message instead.",
    "ODIA_VOICE_API_KEY": "Server voice is turned off.",
}
SCRIPT_TO_LANG = {"bengali": "bn", "odia": "or"}  # Devanagari is shared by bho/hi


@dataclass
class Incoming:
    kind: str  # text | audio | image | choice
    text: str = ""
    data: bytes = b""
    mime: str = ""


@dataclass
class Out:
    lang: str
    items: list[dict] = field(default_factory=list)

    def text(self, t: str, speak: bool = False, role: str = "bot") -> None:
        self.items.append({"kind": "text", "text": t, "role": role})
        if speak:
            self.audio(t)

    def audio(self, t: str) -> None:
        wav = _speak(t, self.lang)
        if wav:
            self.items.append(
                {"kind": "audio", "mime": "audio/wav", "audio_b64": base64.b64encode(wav).decode()}
            )
        else:  # simulator reads it aloud with the browser's built-in voice
            self.items.append(
                {
                    "kind": "speak",
                    "text": t,
                    "bcp47": config.lang_cfg(self.lang).get("bcp47", "hi-IN"),
                }
            )

    def choices(self, opts: list[tuple[str, str]]) -> None:
        self.items.append(
            {"kind": "choices", "choices": [{"id": i, "label": lbl} for i, lbl in opts]}
        )

    def card(self, card: dict) -> None:
        self.items.append({"kind": "card", "card": card})


def _speak(text: str, lang: str) -> bytes | None:
    from app.speech import tts

    return tts.synthesize(text, lang)


def _browser_mic(lang: str, out: Out) -> bool:
    """Server speech-to-text is off or failed. If this language falls back to the browser,
    tell the simulator to use Chrome's speech recognition from now on."""
    cfg = config.lang_cfg(lang)
    if cfg["asr"].get("fallback") != "browser":
        return False
    out.items.append({"kind": "mic_fallback", "bcp47": cfg["bcp47"]})
    return True


def _yes_no(lang: str) -> list[tuple[str, str]]:
    return [("yes", config.label(lang, "yes")), ("no", config.label(lang, "no"))]


def _language_menu(out: Out) -> None:
    out.text(config.shared_line("choose_language"))
    out.choices(
        [
            (f"lang:{code}", config.lang_cfg(code)["native_name"])
            for code in config.supported_languages()
        ]
    )


# ---------------------------------------------------------------------------


def handle(session_id: str, msg: Incoming) -> list[dict]:
    s = store.sessions.get(session_id)
    out = Out(lang=s.language or config.languages()["default"])
    try:
        _handle(s, msg, out)
    except config.KeyNotSet as e:
        # A feature that needs a key is switched off: say so plainly, keep the session usable.
        log.info("feature off: %s", e)
        offer = (
            samples.offer_items(s.language) if e.name == "ANTHROPIC_API_KEY" and s.language else []
        )
        if offer:  # no live answers: offer the recorded samples instead
            out.items += offer
            return out.items
        out.text(f"🔑 Key not set. {KEY_HELP.get(e.name, '')}".strip(), role="system")
        if e.name in ("WISPR_API_KEY", "ODIA_VOICE_API_KEY"):
            lang = s.language or out.lang
            if _browser_mic(lang, out):
                out.text(config.line(lang, "voice_retry"))
            else:
                out.text(config.line(lang, "voice_unavailable"))
    except llm.LLMError as e:
        log.warning("LLM failure: %s", e)
        out.text(escalation.escalate(s, f"llm error: {e}"), speak=True)
        s.step = "done"
    return out.items


def _handle(s: Session, msg: Incoming, out: Out) -> None:
    # 0. recorded sample replay (offered only when ANTHROPIC_API_KEY is not set)
    if msg.kind == "choice" and samples.is_sample_choice(msg.text):
        lang, items = samples.play(msg.text)
        if lang:
            out.lang = lang
            out.items += items
        return

    # 1. language choice
    if msg.kind == "choice" and msg.text.startswith("lang:"):
        code = msg.text.split(":", 1)[1]
        if code in config.supported_languages():
            s.language, out.lang = code, code
            s.other_lang_streak = 0
            if not s.consent and config.languages().get("ask_consent", True):
                s.step = "consent"
                out.text(config.line(code, "consent"), speak=True)
                out.choices(_yes_no(code))
            else:
                s.step = "awaiting_problem"
                out.text(config.line(code, "ask_problem"), speak=True)
                if not config.key_set("ANTHROPIC_API_KEY"):
                    out.items += samples.offer_items(code)
        return
    if s.language is None:
        _language_menu(out)
        return
    lang = s.language

    # 2. turn audio into text
    text = msg.text.strip()
    if msg.kind == "audio":
        res = intake.transcribe_audio(msg.data, lang)
        if not res.ok:
            log.info("intake failed: %s", res.reason)
            key = {"too_short": "too_short", "low_confidence": "rerecord"}.get(
                res.reason, "voice_unavailable"
            )  # asr_error: service down or no key
            if key == "voice_unavailable" and _browser_mic(lang, out):
                key = "voice_retry"  # the next tap on the mic uses Chrome's recognition
            out.text(config.line(lang, key), speak=True)
            return
        text = res.text
        out.text(text, role="transcript")
        if res.truncated:
            out.text(config.line(lang, "too_long"))

    # 3. checks that apply at every step
    if text and intake.is_emergency(text):
        out.text(config.line(lang, "emergency"), speak=True)
        return
    if text and intake.is_delete_request(text, lang):
        store.delete_farmer(s.farmer_hash)
        store.sessions.delete(s.id)
        out.text(config.line(lang, "deleted"))
        return
    if text and msg.kind in ("text", "audio") and _maybe_switch_language(s, text, out):
        return

    # 4. consent gate
    if s.step == "consent":
        answer = (
            True
            if msg.text == "yes"
            else False
            if msg.text == "no"
            else intake.yes_or_no(text, lang)
        )
        if answer:
            s.consent = True
            s.step = "awaiting_problem"
            out.text(config.line(lang, "ask_problem"), speak=True)
            if not config.key_set("ANTHROPIC_API_KEY"):
                out.items += samples.offer_items(lang)
        else:
            out.text(config.line(lang, "consent_declined"))
            out.choices(_yes_no(lang))
        return

    # 5. photos
    if msg.kind == "image":
        _handle_photo(s, msg, out)
        return

    if s.step in ("awaiting_problem", "done"):
        if s.step == "done":
            s.reset_case()
        _new_problem(s, text, out)
    elif s.step == "confirming":
        _confirm(s, msg, text, out)
    elif s.step in ("feedback", "adding_context"):
        _feedback(s, msg, text, out)
    elif s.step == "fixing":
        if msg.kind == "choice" and msg.text.startswith("slot:"):
            s.focus_slot = msg.text.split(":", 1)[1]
            out.text(
                config.line(lang, "reask_slot", slot=config.label(lang, s.focus_slot)), speak=True
            )
        elif text and s.focus_slot:
            rb = readback.extract(text, lang, current=s.slots, focus=s.focus_slot)
            if _emergency(rb, lang, out):
                return
            if not rb.is_farming:
                out.text(config.line(lang, "off_topic"), speak=True)
                out.text(config.line(lang, "reask_slot", slot=config.label(lang, s.focus_slot)))
                return
            s.slots, s.crop_key = rb.slots, rb.crop_key
            s.transcript += f"\n{text}"
            s.focus_slot = None
            _read_back(s, rb.readback, out)
    elif s.step == "photo_offer":
        if msg.kind == "choice" and msg.text == "photo:skip":
            if s.misses >= 2:
                out.text(escalation.escalate(s, "read-back failed twice, no photo"), speak=True)
                s.step = "done"
            else:
                _diagnose(s, out)
        else:
            out.text(config.line(lang, "ask_photo"))
            _photo_choices(s, out)


def _maybe_switch_language(s: Session, text: str, out: Out) -> bool:
    script = intake.detect_script(text)
    other = SCRIPT_TO_LANG.get(script or "")
    if script == "devanagari" and s.language in ("bn", "or"):
        other = "hi"
    if not other or other == s.language:
        s.other_lang_streak, s.other_lang = 0, None
        return False
    s.other_lang_streak = s.other_lang_streak + 1 if s.other_lang == other else 1
    s.other_lang = other
    if s.other_lang_streak < 2:
        return False  # never switch on one note
    name = config.lang_cfg(other)["native_name"]
    out.text(config.line(other, "switch_language", language=name))
    out.choices(
        [
            (f"lang:{other}", name),
            (f"lang:{s.language}", config.lang_cfg(s.language)["native_name"]),
        ]
    )
    s.other_lang_streak = 0
    return True


def _emergency(rb, lang: str, out: Out) -> bool:
    """Second net after the word list: the model spotted possible poisoning or injury."""
    if rb.is_emergency:
        out.text(config.line(lang, "emergency"), speak=True)
    return rb.is_emergency


def _new_problem(s: Session, text: str, out: Out) -> None:
    lang = s.language
    if not text:
        out.text(config.line(lang, "ask_problem"), speak=True)
        return
    if s.clarify_text:  # the farmer is answering "which crop, what do you see?"
        text, s.clarify_text, asked_once = f"{s.clarify_text}\n{text}", "", True
    else:
        asked_once = False
    rb = readback.extract(text, lang, vision_signs=s.vision.visible_signs if s.vision else None)
    if _emergency(rb, lang, out):
        return
    if not rb.is_farming:
        out.text(config.line(lang, "off_topic"), speak=True)
        return
    if rb.crop_key == "other":
        # not paddy or wheat: say so plainly, give KCC, keep the case for an expert
        s.slots, s.crop_key, s.transcript = rb.slots, rb.crop_key, text
        escalation.escalate(s, f"crop out of scope: {rb.slots.crop}")
        out.text(config.line(lang, "crop_not_covered"), speak=True)
        s.step = "done"
        return
    if rb.crop_key == "unknown" and not asked_once and not s.vision:
        # no crop named: ask once for the crop and what they see. A named crop is never
        # asked again (a report like "hoppers seen, no damage" may have no symptom slot).
        s.clarify_text = text
        out.text(config.line(lang, "ask_details"), speak=True)
        return
    _warn_banned(s, rb, text, out)
    s.slots, s.crop_key, s.transcript = rb.slots, rb.crop_key, text
    s.misses = 0
    _read_back(s, rb.readback, out)


def _warn_banned(s: Session, rb, text: str, out: Out) -> None:
    """The farmer named a banned or restricted product: say so at once, in code. The diagnosis
    is told not to repeat the name, so approved advice still follows."""
    named = " ".join([*rb.products, text])
    crop = rb.crop_key if rb.crop_key in ("paddy", "wheat") else ""
    hits = [b.name for b in safety_data.banned_hits(named, crop) if b.name not in s.banned_asked]
    if not hits:
        return
    s.banned_asked += hits
    out.text(config.line(s.language, "banned_warning", product=", ".join(hits)), speak=True)


def _read_back(s: Session, line: str, out: Out) -> None:
    lang = s.language
    s.step = "confirming"
    out.text(f"{line} {config.line(lang, 'confirm_q')}", speak=True)
    out.choices(_yes_no(lang))


def _confirm(s: Session, msg: Incoming, text: str, out: Out) -> None:
    lang = s.language
    answer = (
        True if msg.text == "yes" else False if msg.text == "no" else intake.yes_or_no(text, lang)
    )
    if answer is None:
        # farmer said something new: treat it as a fresh description
        _new_problem(s, text, out)
        return
    if answer:
        if s.crop_key not in ("paddy", "wheat"):
            escalation.escalate(s, f"crop out of scope: {s.slots.crop}")
            out.text(config.line(lang, "crop_not_covered"), speak=True)
            s.step = "done"
            return
        if s.vision:
            _diagnose(s, out)
            return
        s.step = "photo_offer"
        out.text(config.line(lang, "ask_photo"), speak=True)
        _photo_choices(s, out)
        return
    s.misses += 1
    if s.misses >= 2:
        s.step = "photo_offer"
        out.text(config.line(lang, "ask_photo"), speak=True)
        _photo_choices(s, out)
        return
    s.step = "fixing"
    out.text(config.line(lang, "which_wrong"))
    out.choices([(f"slot:{k}", config.label(lang, k)) for k in SLOT_KEYS])


def _photo_choices(s: Session, out: Out) -> None:
    out.choices(
        [
            ("photo:camera", config.label(s.language, "take_photo")),
            ("photo:upload", config.label(s.language, "upload_photo")),
            ("photo:skip", config.label(s.language, "skip")),
        ]
    )


def _handle_photo(s: Session, msg: Incoming, out: Out) -> None:
    lang = s.language
    v = vision.describe(msg.data, msg.mime)
    if v.image_quality != "good":
        out.text(config.line(lang, "photo_blurry"), speak=True)
        return
    s.vision = v
    if s.step in ("awaiting_problem", "done"):
        s.reset_case()
        s.vision = v
        s.step = "awaiting_problem"
        out.text(config.line(lang, "ask_crop_for_photo"), speak=True)
        return
    if s.step == "photo_offer":
        _diagnose(s, out)
    elif s.step == "confirming":
        # photo arrived before the farmer confirmed: keep it and ask again
        out.text(config.line(lang, "confirm_q"))
        out.choices(_yes_no(lang))


def _diagnose(s: Session, out: Out) -> None:
    lang = s.language
    s.step = "done"
    res = orchestrator.run(
        s.slots, s.crop_key, s.transcript, lang, s.vision, banned_asked=s.banned_asked
    )
    audit = {
        "farmer_hash": s.farmer_hash,
        "language": lang,
        "transcript": s.transcript,
        "slots": s.slots.model_dump(),
        "models": {"orchestrator": llm.SONNET, "readback_composer": llm.HAIKU},
    }
    if res.diagnosis is None:
        store.write_audit({**audit, "verdict": {"status": "block", "reasons": [res.error]}})
        out.text(escalation.escalate(s, f"orchestrator: {res.error}"), speak=True)
        return
    verdict = safety.check(res.diagnosis, s.crop_key, res.allowed_source_ids)
    store.write_audit(
        {
            **audit,
            "diagnosis": res.diagnosis.model_dump(),
            "verdict": verdict.model_dump(),
            "source_ids": sorted({a.source_id for a in verdict.actions}),
        }
    )
    if verdict.status == "block":
        out.text(
            escalation.escalate(
                s, "; ".join(verdict.reasons), {"diagnosis": res.diagnosis.model_dump()}
            ),
            speak=True,
        )
        return
    reply = composer.compose(res.diagnosis, verdict, lang)
    out.card(reply.card)
    out.audio(reply.voice_text)
    out.text(reply.voice_text)  # everything spoken can also be read
    if verdict.status == "suspected":
        # safe steps went out; the case still goes to an expert and the farmer to KCC
        escalation.escalate(
            s, "suspected: " + "; ".join(verdict.reasons), {"diagnosis": res.diagnosis.model_dump()}
        )
        out.text(config.line(lang, "suspected_kcc"), speak=True)
    _ask_feedback(s, out)


def _ask_feedback(s: Session, out: Out) -> None:
    """After an answer: is the farmer happy with it, or do they want to add more details?"""
    s.step = "feedback"
    out.text(config.line(s.language, "satisfied_q"), speak=True)
    out.choices(
        [
            ("after:ok", config.label(s.language, "ok")),
            ("after:more", config.label(s.language, "add_more")),
        ]
    )


def _feedback(s: Session, msg: Incoming, text: str, out: Out) -> None:
    lang = s.language
    if s.step == "feedback":
        answer = (
            True
            if msg.text == "after:ok"
            else False
            if msg.text == "after:more"
            else intake.yes_or_no(text, lang)
            if text
            else None
        )
        if answer:
            s.step = "done"
            out.text(config.line(lang, "thanks"), speak=True)
            return
        if answer is False or not text:
            s.step = "adding_context"
            out.text(config.line(lang, "add_context"), speak=True)
            return
    if not text:
        out.text(config.line(lang, "add_context"), speak=True)
        return
    # Extra details (typed, spoken, or straight after the answer): add them and answer again,
    # but only if they are about crops. Off-topic text never reaches the diagnosis.
    rb = readback.extract(text, lang, open_case=s.slots)
    if _emergency(rb, lang, out):
        return
    if not rb.is_farming:
        s.step = "adding_context"
        out.text(config.line(lang, "off_topic"), speak=True)
        return
    if rb.crop_key in ("paddy", "wheat", "other") and rb.crop_key != s.crop_key:
        # a different crop is a new problem, not more detail on this one
        s.reset_case()
        s.slots, s.crop_key, s.transcript = rb.slots, rb.crop_key, text
        _read_back(s, rb.readback, out)
        return
    _warn_banned(s, rb, text, out)
    s.transcript += f"\nMore details from the farmer: {text}"
    _diagnose(s, out)
