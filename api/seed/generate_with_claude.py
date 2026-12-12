"""(Re)generate topic groups of vocab.txt with Claude.

    ANTHROPIC_API_KEY=... python3 api/seed/generate_with_claude.py kitchen park
    python3 api/seed/build_seed.py        # rebuild groups.json
    git diff api/seed/                    # review, then commit

Replaces the named "## key|Name" sections of vocab.txt (other groups are left
alone). The app never calls this at runtime; the committed JSON is the source
of truth. The current vocab.txt was written by Claude directly in the build
session, before an API key was configured on the server.
"""
import json
import os
import sys
from pathlib import Path

import anthropic

SEED = Path(__file__).parent
MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")

THEMES = {  # key: (name, brief, n) - order in vocab.txt is the teaching order
    "everyday": ("Everyday life", "the most useful everyday words for home, routine and small talk: core verbs, home nouns, time adverbs, greetings", 30),
    "connectors": ("Connectors", "discourse connectors and fillers for speaking fluently (pero, sin embargo, o sea, igual...)", 30),
    "people": ("People & feelings", "family, friends, personality adjectives, emotions and relationship verbs", 30),
    "kitchen": ("Kitchen", "mostly kitchen nouns (utensils, appliances, Chilean food), plus kitchen verbs and a few useful phrases", 30),
    "town": ("Around town", "getting around a Chilean city: transport, streets, shops, directions", 30),
    "park": ("Park", "things, people and activities in a city park", 30),
    "landscape": ("Landscape", "landscape and geography words useful for describing Chile", 30),
    "work": ("Work & study", "jobs, university, deadlines, exams, with Chilean usage", 30),
    "chilean": ("Chilean", "the most common chilenismos of every word type", 30),
    "idioms": ("Idioms", "idioms and fixed expressions, mostly Chilean, everyday register", 30),
    "health": ("Health & body", "health, illness, body parts and doctor visits", 30),
    "other": ("Other", "high-frequency words that fit no theme: abstract nouns, common verbs, hedges", 30),
}

SCHEMA = {
    "type": "object",
    "properties": {"words": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "es": {"type": "string"}, "en": {"type": "string"},
            "word_type": {"type": "string", "enum": ["noun", "verb", "adjective", "adverb", "expression", "connector", "other"]},
            "is_chilenismo": {"type": "boolean"},
            "example_es": {"type": "string"}, "example_en": {"type": "string"},
        },
        "required": ["es", "en", "word_type", "is_chilenismo", "example_es", "example_en"],
        "additionalProperties": False,
    }}},
    "required": ["words"],
    "additionalProperties": False,
}


def generate(key: str) -> list[dict]:
    name, desc, n = THEMES[key]
    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=MODEL,
        max_tokens=8000,
        system=("You write vocabulary flashcards for an intermediate learner of Spanish who lives in Chile "
                "(other languages: German, English). Chilean usage is welcome where natural; never vosotros."),
        messages=[{"role": "user", "content": (
            f"Write {n} flashcards for the topic group '{name}': {desc}. Most useful words first, "
            "a realistic mix of word types (nouns, verbs, adjectives, connectors, fixed expressions) for the theme. "
            "es in dictionary form (nouns with article), en a short gloss for one meaning, "
            "a short natural example sentence set in everyday Chilean life, and its English translation.")}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    if resp.stop_reason != "end_turn":
        raise SystemExit(f"{key}: stopped with {resp.stop_reason}")
    text = next(b.text for b in resp.content if b.type == "text")
    return json.loads(text)["words"]


def main(keys: list[str]):
    path = SEED / "vocab.txt"
    header, sections, cur = [], {}, None
    for line in path.read_text().splitlines():
        if line.startswith("## "):
            cur = line[3:].split("|", 1)[0].strip()
            sections[cur] = []
        elif cur is None:
            header.append(line)
        elif line:
            sections[cur].append(line)
    for key in keys:
        words = generate(key)
        sections[key] = [
            "|".join([w["es"], w["en"], w["word_type"], "1" if w["is_chilenismo"] else "0",
                      w["example_es"], w["example_en"]]).replace("\n", " ")
            for w in words
        ]
        print(f"{key}: {len(words)} words")
    order = [k for k in THEMES if k in sections] + [k for k in sections if k not in THEMES]
    out = header + [l for k in order for l in [f"## {k}|{THEMES[k][0] if k in THEMES else k}", *sections[k]]]
    path.write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    keys = sys.argv[1:] or list(THEMES)
    unknown = [k for k in keys if k not in THEMES]
    if unknown:
        raise SystemExit(f"unknown theme(s): {unknown}; choose from {list(THEMES)}")
    main(keys)
