from app import config
from app.agents import intake

REQUIRED_LINES = [
    "too_short",
    "voice_unavailable",
    "consent",
    "consent_declined",
    "ask_problem",
    "rerecord",
    "too_long",
    "confirm_q",
    "which_wrong",
    "reask_slot",
    "ask_photo",
    "photo_blurry",
    "ask_crop_for_photo",
    "escalate",
    "emergency",
    "off_topic",
    "deleted",
    "switch_language",
    "dose_line",
    "source_line",
    "dose_unverified",
    "satisfied_q",
    "add_context",
    "thanks",
]
REQUIRED_LABELS = [
    "yes",
    "no",
    "crop",
    "symptom",
    "since_when",
    "send_photo",
    "take_photo",
    "upload_photo",
    "skip",
    "unit_ml",
    "unit_g",
    "problem",
    "todo",
    "dose",
    "source",
    "ok",
    "add_more",
]


def test_every_language_has_providers_and_script():
    for code in config.supported_languages():
        cfg = config.lang_cfg(code)
        assert cfg["asr"]["provider"] and cfg["tts"]["provider"] and cfg["script"]


def test_every_language_has_every_line_and_label():
    for code in config.supported_languages():
        for key in REQUIRED_LINES:
            assert config.line(
                code,
                key,
                slot="x",
                language="x",
                product="P",
                tank_dose="1",
                unit="g",
                days=1,
                sources="S",
            )
        for key in REQUIRED_LABELS:
            assert config.label(code, key)


def test_escalation_line_has_kcc_number():
    for code in config.supported_languages():
        assert config.KCC_NUMBER in config.line(code, "escalate")


def test_yes_no_detection():
    assert intake.yes_or_no("हाँ", "hi") is True
    assert intake.yes_or_no("नहीं", "hi") is False
    assert intake.yes_or_no("হ্যাঁ", "bn") is True
    assert intake.yes_or_no("haan ji", "hi") is True
    assert intake.yes_or_no("धान के पत्ते पीले हो गए हैं एक हफ्ते से", "hi") is None


def test_script_detection():
    assert intake.detect_script("ধানের পাতা হলুদ") == "bengali"
    assert intake.detect_script("धान के पत्ता") == "devanagari"
    assert intake.detect_script("ok") is None


def test_emergency_and_delete():
    assert intake.is_emergency("hamra bhai zeher pi liya")
    for t in [
        "मेरे भाई ने गलती से कीटनाशक पी लिया है",
        "स्प्रे करने के बाद सांस लेने में दिक्कत",
        "আমার ভাই কীটনাশক খেয়ে ফেলেছে",
        "ମୋ ଭାଇ କୀଟନାଶକ ପିଇଦେଇଛି",
        "ସ୍ପ୍ରେ କଲାପରେ ମୁଣ୍ଡ ବୁଲାଉଛି",
    ]:
        assert intake.is_emergency(t), t
    assert not intake.is_emergency("धान की पत्तियाँ पीली हो रही हैं")
    assert intake.is_delete_request("mera data hatao", "hi")
