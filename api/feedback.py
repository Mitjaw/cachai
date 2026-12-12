"""Vocabulary feedback from Claude, as strict JSON via structured outputs."""
from __future__ import annotations

import json
import os

import anthropic
from pydantic import BaseModel, ValidationError

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
EFFORT = os.environ.get("FEEDBACK_EFFORT", "medium")

WORD_TYPES = ["noun", "verb", "adjective", "adverb", "expression", "connector", "other"]

MODES = {
    "chileno": (
        "Chileno: Chilean colloquial Spanish as spoken in Santiago among friends. Chilenismos are "
        "encouraged where a Chilean would naturally use them (e.g. 'al tiro', 'harto', 'cachar', "
        "'fome', 'la once', 'pololo'). Never use vosotros. Mark real chilenismos with is_chilenismo=true."
    ),
    "neutral": (
        "Neutral: standard Latin American Spanish that is understood everywhere from Mexico to "
        "Argentina. Avoid strongly regional slang (including chilenismos) and never use vosotros."
    ),
    "profesional": (
        "Profesional: more formal, polished vocabulary that sounds good at work, in a meeting or an "
        "interview in Latin America. Prefer precise verbs and register-appropriate expressions. "
        "Never use vosotros."
    ),
}

SYSTEM = """You are a vocabulary coach for an advanced-beginner to intermediate learner of Spanish \
who lives in Chile. Their other languages are German and English. They just spoke freely for about \
a minute about a topic card, and you get the automatic transcript.

Your only job is VOCABULARY. Do not give grammar tips. Do not comment on pronunciation or accent. \
Idioms, collocations and fixed expressions count as vocabulary and are welcome.

Read the transcript for two kinds of opportunities and mix them in ONE list:
1. Words the speaker was missing. The transcript comes from speech recognition, which tends to \
smooth over mistakes, so treat these as strong signals: hesitations and fillers (eh, este, mmm, \
o sea), "¿cómo se dice?", circumlocution ("una cosa para cocinar la carne"), and English or German \
words slipped in. Give them the word they were looking for.
2. Better or richer words that would have improved what they actually said: a more precise verb \
instead of hacer/tener/poner, a natural expression instead of a literal one, a word that adds \
nuance.

Rules for the list:
- 5 to 8 items, the most useful first. Fewer, sharper items beat padding.
- es: the Spanish word or expression in dictionary form (infinitive for verbs; include the article \
for nouns, e.g. "la parrilla"; reflexive verbs with -se).
- en: a short English gloss for THIS meaning (one meaning per item).
- example_es: wherever possible, the speaker's OWN sentence from the transcript, rewritten so it \
uses the new word (keep their content, fix it lightly). Otherwise a short natural sentence about \
the topic.
- example_en: English translation of example_es.
- word_type: one of noun, verb, adjective, adverb, expression, connector, other.
- is_chilenismo: true only for genuinely Chilean usage.
- Do not suggest words the speaker already used correctly and naturally.
- If the transcript is empty or nearly empty, suggest the core vocabulary someone would need to \
talk about this topic."""

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "es": {"type": "string"},
                    "en": {"type": "string"},
                    "example_es": {"type": "string"},
                    "example_en": {"type": "string"},
                    "word_type": {"type": "string", "enum": WORD_TYPES},
                    "is_chilenismo": {"type": "boolean"},
                },
                "required": ["es", "en", "example_es", "example_en", "word_type", "is_chilenismo"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}


class Item(BaseModel):
    es: str
    en: str
    example_es: str
    example_en: str
    word_type: str
    is_chilenismo: bool


class Feedback(BaseModel):
    items: list[Item]


class FeedbackError(Exception):
    pass


_client: anthropic.AsyncAnthropic | None = None


def client() -> anthropic.AsyncAnthropic:
    global _client
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise FeedbackError("ANTHROPIC_API_KEY is not set on the server yet.")
    if _client is None:
        _client = anthropic.AsyncAnthropic(timeout=120.0)
    return _client


async def get_feedback(transcript: str, topic: str, mode: str) -> dict:
    user = (
        f"Mode — {MODES.get(mode, MODES['chileno'])}\n\n"
        f"Topic card: {topic}\n\n"
        f"Transcript:\n<transcript>\n{transcript or '(empty)'}\n</transcript>"
    )
    try:
        resp = await client().messages.create(
            model=MODEL,
            max_tokens=4000,
            system=SYSTEM,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
        )
    except anthropic.AuthenticationError as e:
        raise FeedbackError("The Anthropic API key was rejected.") from e
    except anthropic.RateLimitError as e:
        raise FeedbackError("Rate limited by the Anthropic API — try again in a moment.") from e
    except anthropic.APIStatusError as e:
        raise FeedbackError(f"Anthropic API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise FeedbackError("Could not reach the Anthropic API.") from e

    if resp.stop_reason == "refusal":
        raise FeedbackError("The model declined this transcript.")
    if resp.stop_reason == "max_tokens":
        raise FeedbackError("The feedback was cut off (max_tokens).")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        fb = Feedback.model_validate(json.loads(text))
    except (json.JSONDecodeError, ValidationError) as e:
        raise FeedbackError("The model returned malformed JSON.") from e
    items = [i.model_dump() for i in fb.items[:8]]
    return {"items": items, "model": resp.model,
            "usage": {"in": resp.usage.input_tokens, "out": resp.usage.output_tokens}}


# ── AI vocabulary lists ─────────────────────────────────────────────────────
LIST_SIZES = (10, 20, 30, 50)

LIST_MODES = {
    "chileno": (
        "Chileno: the colloquial Spanish of Santiago among friends. Use chilenismos where a Chilean "
        "would really say them (and mark them is_chilenismo=true). Never use vosotros; tú forms, "
        "voseo only inside fixed Chilean expressions."
    ),
    "neutral": (
        "Neutral: standard Latin American Spanish understood from Mexico to Argentina. No strongly "
        "regional slang, no vosotros."
    ),
    "profesional": (
        "Profesional: formal, polished register for work, meetings and writing in Latin America. "
        "Precise verbs, usted in examples where it fits, no slang, no vosotros."
    ),
}

LIST_SYSTEM = """You build vocabulary lists for an advanced-beginner to intermediate learner of \
Spanish who lives in Chile. Their other languages are German and English. The list goes straight \
into their flashcard deck, so every item must be worth learning.

What to include:
- Vocabulary that people actually use when they talk about the topic, in practice, today. Pick \
the words a native speaker would reach for, not dictionary curiosities.
- For technical or modern topics, use the terms Spanish speakers really say, including common \
anglicisms ("machine learning", "dataset", "el feedback", "hacer deploy") instead of forced \
literal translations nobody uses. If both are common, prefer the one heard more and mention the \
other in the gloss.
- A sensible mix of word types: mostly nouns and verbs, plus adjectives and fixed expressions or \
collocations that make speech sound natural. No grammar words (articles, pronouns) unless they \
are part of a fixed expression.
- Order: most useful and frequent first.
- No duplicates, one meaning per item.

Fields:
- es: dictionary form. Infinitive for verbs, -se for reflexive verbs, the article for nouns \
("el diagnóstico"), "el/la" form for nouns with both genders ("el médico / la médica").
- en and de: a short English and German gloss for THIS meaning. German nouns with their article \
("der Befund").
- word_type: noun, verb, adjective, adverb, expression, connector or other.
- example_es: one short, natural sentence a learner could say themselves, in the requested \
register, using the word. example_en and example_de: its translations.
- is_chilenismo: true only for genuinely Chilean usage.
- name: a short list name (2 to 4 words, title case, in the language the topic was written in)."""

LIST_ITEM_PROPS = {
    "es": {"type": "string"}, "en": {"type": "string"}, "de": {"type": "string"},
    "word_type": {"type": "string", "enum": WORD_TYPES},
    "example_es": {"type": "string"}, "example_en": {"type": "string"}, "example_de": {"type": "string"},
    "is_chilenismo": {"type": "boolean"},
}
LIST_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "items": {
            "type": "array",
            "items": {"type": "object", "properties": LIST_ITEM_PROPS,
                      "required": list(LIST_ITEM_PROPS), "additionalProperties": False},
        },
    },
    "required": ["name", "items"],
    "additionalProperties": False,
}


class ListItem(BaseModel):
    es: str
    en: str
    de: str
    word_type: str
    example_es: str
    example_en: str
    example_de: str
    is_chilenismo: bool


class GeneratedList(BaseModel):
    name: str
    items: list[ListItem]


async def generate_list(topic: str, mode: str, size: int) -> dict:
    user = (
        f"Mode — {LIST_MODES.get(mode, LIST_MODES['chileno'])}\n\n"
        f"Number of items: exactly {size}.\n\n"
        f"Topic (may be in English, German or Spanish):\n<topic>\n{topic}\n</topic>"
    )
    try:
        # Server-side refusal fallback: if a safety classifier declines, the
        # API retries on a fallback model instead of returning a refusal.
        resp = await client().beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=LIST_SYSTEM,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": LIST_SCHEMA}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            timeout=240.0,
        )
    except anthropic.AuthenticationError as e:
        raise FeedbackError("The Anthropic API key was rejected.") from e
    except anthropic.RateLimitError as e:
        raise FeedbackError("Rate limited by the Anthropic API. Try again in a moment.") from e
    except anthropic.APIStatusError as e:
        raise FeedbackError(f"Anthropic API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise FeedbackError("Could not reach the Anthropic API.") from e

    if resp.stop_reason == "refusal":
        raise FeedbackError("The model declined this topic.")
    if resp.stop_reason == "max_tokens":
        raise FeedbackError("The list was cut off. Try a smaller size.")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        gl = GeneratedList.model_validate(json.loads(text))
    except (json.JSONDecodeError, ValidationError) as e:
        raise FeedbackError("The model returned malformed JSON.") from e
    seen, items = set(), []
    for it in gl.items:
        k = (it.es.strip().lower(), it.en.strip().lower())
        if k in seen or not it.es.strip():
            continue
        seen.add(k)
        d = it.model_dump()
        if d["word_type"] not in WORD_TYPES:
            d["word_type"] = "other"
        items.append(d)
    return {"name": gl.name.strip()[:60] or topic[:60], "items": items[:size], "model": resp.model,
            "usage": {"in": resp.usage.input_tokens, "out": resp.usage.output_tokens}}
