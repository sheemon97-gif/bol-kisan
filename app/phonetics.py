"""Match English pesticide names against the same names spelled in Indic script.

Vowels are spelled too differently to compare, so both sides are reduced to a consonant
skeleton: 'Carbofuran' and 'कार्बोफ्यूरान' both become 'krbprn'.
This is a safety net and errs towards a match: the cost of a false match is a retry or the helpline.
"""

from __future__ import annotations

import re
import unicodedata

MIN_SKELETON = 5
MAX_SUFFIX = 2  # case endings, e.g. Bengali '-এর' adds one consonant

# Everyday words that sound like a 4-consonant product name ("free", "to understand").
EVERYDAY = {"বিনামূল্যে", "समझने"}

# Bengali and Odia blocks share Devanagari's layout, so letters map by offset.
_BASES = {0x0900: 0x0900, 0x0980: 0x0900, 0x0B00: 0x0900}
_DEV = {
    **dict.fromkeys("कख", "k"),
    **dict.fromkeys("गघ", "g"),
    **dict.fromkeys("चछ", "c"),
    **dict.fromkeys("जझ", "j"),
    **dict.fromkeys("टठतथ", "t"),
    **dict.fromkeys("डढदध", "d"),
    **dict.fromkeys("ङञणनं", "n"),
    **dict.fromkeys("पफ", "p"),
    **dict.fromkeys("बभव", "b"),
    **dict.fromkeys("शषस", "s"),
    "म": "m",
    "र": "r",
    "ल": "l",
    "ळ": "l",
}
_VOWEL = {
    **dict.fromkeys("eiyइईएऐिीेै", "e"),
    **dict.fromkeys("ouउऊओऔुूोौॉऑ", "o"),
}
_LATIN = {"f": "p", "v": "b", "w": "b", "z": "j", "q": "k", "x": "ks"}


def _fold(s: str) -> str:
    s = re.sub(r"m(?=[pb])", "n", s)
    return re.sub(r"(.)\1+", r"\1", s)


def skeleton(word: str) -> str:
    out = []
    w = unicodedata.normalize("NFC", word.lower())
    for a, b in (
        ("ph", "p"),
        ("th", "t"),
        ("sch", "s"),
        ("ch", "k"),
        ("sh", "s"),
        ("ck", "k"),
        ("qu", "kw"),
    ):
        w = w.replace(a, b)
    for i, ch in enumerate(w):
        nxt = w[i + 1 : i + 2]
        if "a" <= ch <= "z":
            if ch in "aeiouhy":
                continue
            if ch == "c":
                out.append("s" if nxt and nxt in "eiy" else "k")
            elif ch == "g":
                out.append("j" if nxt and nxt in "ei" else "g")
            else:
                out.append(_LATIN.get(ch, ch))
            continue
        base = _BASES.get(ord(ch) & ~0x7F)
        if base:
            out.append(_DEV.get(chr(base + (ord(ch) & 0x7F)), ""))
    return _fold("".join(out))


def _with_vowels(word: str) -> str:
    """Coarse spelling that keeps vowels: 'phorate' and 'फोरेट' both give 'poret'."""
    w = unicodedata.normalize("NFC", word.lower())
    if w.isascii():
        w = re.sub(r"ate$", "et", w)
        out = [skeleton(c) or _VOWEL.get(c, "") for c in w.replace("ph", "f").replace("th", "t")]
    else:
        out = []
        for ch in w:
            base = _BASES.get(ord(ch) & ~0x7F)
            dev = chr(base + (ord(ch) & 0x7F)) if base else ""
            out.append(_DEV.get(dev) or _VOWEL.get(dev, ""))
    return _fold("".join(out))


def mentions(text: str, name: str) -> bool:
    """True if words in `text` sound like `name`.

    Long names may carry a case ending. Names with 4 consonants must match a whole word, and
    names with 3 must match on vowels too, so that everyday words are not caught.
    """
    target, words = skeleton(name), len(name.split())
    if len(target) < 3:
        return False
    toks = re.findall(r"[a-z\u0900-\u0dff\u200c\u200d]+", text.lower())
    if len(target) < MIN_SKELETON:
        same = [t for t in toks if t not in EVERYDAY and skeleton(t) == target]
        return any(len(target) == 4 or _with_vowels(t) == _with_vowels(name) for t in same)
    sk = [skeleton(t) for t in toks]
    for i in range(len(sk)):
        run = _fold("".join(sk[i : i + words]))
        if run.startswith(target) and len(run) - len(target) <= MAX_SUFFIX:
            return True
    return False
