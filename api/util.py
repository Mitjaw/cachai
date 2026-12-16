"""Small helpers shared by routes and the migration."""
from __future__ import annotations

import re
import unicodedata

ARTICLES = re.compile(r"^(el|la|los|las|un|una|unos|unas)\s+")
STOP_EN = {"to", "a", "an", "the", "be", "of", "sth", "sb", "something", "someone", "one's", "oneself", "get", "for"}


def norm_es(s: str) -> str:
    s = unicodedata.normalize("NFC", s).lower().strip()
    s = re.sub(r"[¡!¿?.,;:\"'()…]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return ARTICLES.sub("", s)


def en_tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z']+", s.lower()) if t not in STOP_EN}


def find_existing(cards, es: str, en: str):
    """Same Spanish word and an overlapping English meaning → same card.
    Same word with an unrelated gloss is a different meaning (polysemy) and
    gets its own card."""
    key = norm_es(es)
    toks = en_tokens(en)
    for c in cards:
        if norm_es(c["es"]) != key:
            continue
        if not toks or not en_tokens(c["en"]) or toks & en_tokens(c["en"]):
            return c
    return None


# ── text hygiene ────────────────────────────────────────────────────────────
# Invisible characters are a known prompt-injection carrier ("ASCII
# smuggling": Unicode tag characters, zero-width and bidi controls, variation
# selectors) and a spoofing tool in displayed text. Learner text never needs them.
_INVISIBLE = re.compile(
    "[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e"
    "\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff9-\ufffb"
    "\U000e0000-\U000e007f\U000e0100-\U000e01ef]")


def clean_text(s: str | None, *, multiline: bool = False) -> str:
    """NFC-normalise, drop control/format/private-use/invisible characters,
    and collapse whitespace (keeping newlines only when multiline)."""
    if not s:
        return ""
    s = _INVISIBLE.sub("", unicodedata.normalize("NFC", s))
    keep = "\n\t" if multiline else ""
    s = "".join(ch for ch in s if ch in keep or unicodedata.category(ch) not in ("Cc", "Cf", "Co", "Cs"))
    if multiline:
        s = re.sub(r"[ \t]+", " ", s)
        s = re.sub(r"\n{3,}", "\n\n", s)
        return s.strip()
    return re.sub(r"\s+", " ", s).strip()
