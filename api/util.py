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
