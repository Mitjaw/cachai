<p align="center"><img src="web/app/icon.png" width="96" alt="CachAI icon: a yellow badge with ¿?"></p>

<h1 align="center">CachAI</h1>

<p align="center"><b>Chilean Spanish speaking practice.</b><br>
Draw a topic card, talk for a minute, learn the words you were missing.</p>

> Built during **SourceHacks V1** with Claude Code. Vocabulary data and visual
> style adapted from my earlier personal learning dashboards. Self-hosted
> behind Tailscale; see the demo video.

## What it is

Reading and flashcards don't make you *speak*. CachAI is a phone-first web
app for the step in between: you get a conversation prompt, you talk about it
out loud for 60–90 seconds, and Claude reads your transcript and tells you
which 5–8 words or phrases would have made you sound more natural, with
Chilean slang where a Chilean would use it. One tap saves those words into a
spaced-repetition deck, so what you couldn't say today is what you review
tomorrow.

The name: *¿cachai?* is Chilean for "you get it?". Single user, no login.

## Features

- **Topic cards.** 40 prompts across Chilean daily life, general daily life,
  opinion and storytelling, drawn like cards from a deck (no repeats within 7 days).
- **Three registers.** *Chileno* (colloquial, chilenismos welcome), *Neutral*
  and *Profesional*. Feedback and generated words follow the one you pick.
- **Live transcript while you talk** (browser speech recognition, display only),
  with a canvas particle field reacting to your voice.
- **Fast, local transcription.** faster-whisper on CPU, transcribing
  progressively while you speak: about 9 s from "stop" to transcript for a 60 s take.
- **Vocabulary feedback from Claude.** Strict JSON via structured outputs:
  the word, its meaning in English (and German), an example, and whether it's a chilenismo.
- **Anki-style study deck.** FSRS scheduling with Anki v3-style queues,
  learning steps, a daily new-card cap and "I know it" to skip words you already have.
  360 seed cards in 13 groups, plus your own session words first.
- **AI word lists.** "What do you want to learn?": type or dictate a topic and get
  a 10–50 word list in your chosen register, de-duplicated against your deck.
- **History.** Every take is kept with its audio, transcript and feedback; a
  heatmap and streak track your speaking days.

## Stack

```
web/   Next.js 14 (App Router, standalone build), TypeScript, plain CSS
api/   FastAPI · asyncpg · faster-whisper · Anthropic SDK · py-fsrs · ffmpeg
DB     PostgreSQL 16
audio  ./data/audio/<session>.webm|m4a (git-ignored)
```

Everything runs in Docker Compose. Fonts: Fraunces (display) and Work Sans.

## How it works

```
phone mic ──2 s chunks──▶ FastAPI ──▶ faster-whisper (progressive) ──▶ transcript
                                                                        │
         FSRS deck ◀── save ◀── review list ◀── Claude (structured JSON) ◀┘
```

The details of each step are below, under "How a recording flows".

## Setup

Requirements: Docker with Compose, an [Anthropic API key](https://console.anthropic.com/),
and about 2 GB of RAM for the API container.

```bash
git clone https://github.com/Mitjaw/cachai.git && cd cachai
cp .env.example .env        # set ANTHROPIC_API_KEY and change POSTGRES_PASSWORD (in both places)
docker compose up -d --build
open http://127.0.0.1:3088  # the first transcription downloads the whisper model (~150 MB for base)
```

Ports are bound to `127.0.0.1` only. To use it from your phone, put it
behind a reverse proxy with HTTPS (the microphone needs a secure origin) or
a VPN such as Tailscale. Docker-published ports bypass host firewalls like
UFW, so don't publish them on `0.0.0.0`.

To use an existing Postgres instead of the bundled one, remove
`COMPOSE_PROFILES=db` from `.env` and point `DATABASE_URL` at your database.
The schema is created at API startup and the seed data is loaded automatically.

### Configuration (`.env`)

| var | default | |
|---|---|---|
| `DATABASE_URL` | (required) | `postgresql://user:pass@host:5432/db` |
| `ANTHROPIC_API_KEY` | (empty) | feedback errors with a clear message until this is set |
| `ANTHROPIC_MODEL` | `claude-sonnet-5-5` | e.g. `claude-haiku-5-5` for cheaper, faster feedback |
| `FEEDBACK_EFFORT` | `medium` | `output_config.effort` |
| `WHISPER_MODEL` | `small` (`.env.example`: `base`) | `small` is more accurate but slower, see below |
| `WHISPER_BEAM` / `WHISPER_THREADS` | `1` / `3` | |
| `LISTS_DAILY_CAP` | `40` | AI list generations per study day |
| `TZ_NAME` | `America/Santiago` | time zone of the 04:00 study-day rollover |

After changing `.env`: `docker compose up -d api`.

## How a recording flows

1. The phone records Opus/WebM mono at 48 kbps (MP4/AAC on Safari) and
   uploads a 2 s chunk at a time while you talk. Browser echo cancellation and
   noise suppression are off (they band-limited the first recordings to
   8 kHz and gated quiet syllables to digital silence); auto gain stays on.
   What the browser actually delivered (track settings, device, mime) is
   stored per session in `sessions.audio_info`.
   The Web Speech API (`es-CL`, interim, continuous) shows live text: started
   inside the tap (iOS needs the gesture; on Android after the recorder so the
   recorder gets the mic), restarted with backoff when it ends after silences.
   If the browser can't run it, or it takes the mic from the recorder, the
   app says so and keeps recording; the recording always wins. It is display
   only and never sent anywhere. Add `?debug=1` to the URL to see its events.
2. The server appends the chunks to one file and transcribes progressively
   (`api/transcribe.py`). Whenever about 25 s of new audio piles up, it
   transcribes and commits whisper segments that end before the last 4 s.
   On stop, only the tail is left. Then the file is remuxed with
   `ffmpeg -c copy` (same packets, bit-identical audio) to add a duration
   and seek index.
3. The transcript, topic and mode go to Claude (`api/feedback.py`), which
   returns strict JSON via structured outputs: 5–8 vocabulary items.
4. Review list, then save. The save creates a Sessions group. A word that
   already exists (same Spanish, overlapping English gloss) is linked, not
   duplicated. Same Spanish with an unrelated gloss becomes a new card (one
   card per meaning).

### Whisper benchmarks (4-core ARM Neoverse-N1 VPS, int8, beam 1)

Measured on a 62 s Spanish clip:

| model | 4 threads | 3 threads |
|---|---|---|
| base | 21 s | **18 s** |
| small | 59 s | 52 s |

3 threads beat 4 there because another process was pinning one core. Small runs at
about real time, so progressive transcription can't get ahead, and the wait
after a 60 s take was about 30 s. Base gives **about 9 s from stop to
transcript** for a 60 s take. Small also wasn't clearly more accurate on test
audio. Both keep fillers ("eh", "este") thanks to a filler-laden
`initial_prompt`, because those are vocabulary signals.

PyAV 19 is incompatible with faster-whisper 1.2.1, so audio is decoded with
the ffmpeg CLI.

## AI vocabulary lists

The + on the Cards page opens "What do you want to learn?": a topic (typed or
dictated, Spanish or English), tone (the three speak modes) and size
(10/20/30/50). `POST /api/lists/generate` asks Claude (`feedback.py`, same
model and effort env vars as feedback) for strict JSON in the card schema
(es, en, de, word_type, examples in es/en/de, is_chilenismo) plus a list
name; the prompt asks for the words people really use, anglicisms included
for technical topics. Server-side refusal fallback is on
(`server-side-fallback-2026-07-01`, `fallbacks: "default"`). A 10-word list
takes about 10 s.

The preview reuses the feedback rows. Words already in the deck are marked
and linked, not duplicated (their German is filled in if they had none).
`POST /api/lists` creates a group in section `lists` ("My lists"). New cards
join the normal queue after your session words and before the topic
groups, under the same new-card cap. Lists can be deleted from their page:
cards that are also in another group stay, cards only in that list go.

## Animations

Both are drawn in the app, not video. The speaking field
(`components/ParticleField.tsx`) is a canvas dot matrix along the bottom of
the screen, driven by the recorder's AnalyserNode (low frequencies in the
middle, higher toward the edges, adaptive gain). The thinking indicator
(`components/DotMatrix.tsx`) is a 5×5 pixel grid cycling patterns.

## Study queue (`api/srs.py`)

FSRS (py-fsrs 6.3.4) with Anki v3-style queueing: one queue across all cards,
day rollover at 04:00 America/Santiago, learning steps 1 m / 10 m (relearn
10 m), and a new-card cap counted by first reviews today (setting, default
20). Due reviews and new cards are interleaved. Learning cards come back in
the same session (20 min learn-ahead). Button intervals come from an unfuzzed
scheduler, like Anki; the real interval is fuzzed. New-card order: words from
your own sessions first, newest session first, then topic groups by
`order_index`.

**Study one group:** a group's page has "Study this group". It is the same
queue filtered to that group (`?group_id=`): same cards, same FSRS state and
the same global new-card cap, so a review there counts everywhere. Inside a
group, new cards come in the group's own order.

"Learned" means the card has graduated to FSRS Review state. The "I know it"
chip graduates a card with a logged Easy review; un-pinning resets it to new.

## Seed data (`api/seed/`)

- `topics.json`: 40 topic cards, 10 each of Chilean daily life, general
  daily life, opinion and storytelling. `/api/topics/draw` never returns a
  topic you recorded in the last 7 days; if all were, the least recently used.
- `groups.json` is **built** by `build_seed.py` from `vocab.txt` (the
  hand-reviewed source; group order there = teaching order). 13 groups, 360
  cards. The general words are split by level instead of an "Other" bucket
  at the end: "Other · basics" after Everyday life, "Other · next step"
  after Work & study. Cards are keyed by Spanish|English, so moving a word
  between groups keeps its progress.
- `generate_with_claude.py` regenerates `generated.txt` sections through the
  API. The committed version was written by Claude directly while building,
  before the server had an API key.
- Loaded at API startup and skipped when the files' hash is unchanged.
  Content is refreshed; FSRS state is never touched.

## Tests

```bash
cd tests && npm install && npx playwright install chromium && cd ..
CACHAI_WAV=/path/to/spanish.wav node tests/e2e_record.mjs 62 /tmp  # fake-mic recording (creates a session)
node tests/ui_test.mjs /tmp 0       # UI walkthrough + screenshots (toggles one card's chip on/off)
docker compose cp tests/srs_test.py api:/tmp/ && \
  docker compose exec api python /tmp/srs_test.py --unit-only
```

Both browser tests default to `http://127.0.0.1:3088`; set `CACHAI_URL` to
point them elsewhere. `srs_test.py` without `--unit-only` reviews real cards
and then resets them. Only run it before you have real progress.
