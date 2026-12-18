# CachAI

**Turn one minute of speaking into the vocabulary you were missing.**

CachAI helps exchange students, and anyone learning a regional Spanish, close the gap between textbook Spanish and how people actually talk, by turning their own speaking into targeted vocabulary. It's built for Chilean Spanish first.

- **Live app:** [cach-ai.xyz](https://cach-ai.xyz) (free, works without an account)
- **Demo video:** [youtu.be/J5ZZOb07lqw](https://youtu.be/J5ZZOb07lqw)
- **Track:** AI in Education (Ryze Hacks 2026)

## Why I built it

I'm spending an exchange year in Valdivia, Chile. When I arrived, I struggled with Spanish, especially the very distinct Chilean Spanish. I started learning vocabulary with AI, which helped, but it took a lot of trial and error to figure out which words were worth learning. I often forgot words I had already learned, and I almost never got feedback on what I was missing. Nobody wants to correct you every two sentences on how to say something more naturally, especially if they already understand you.

So I built the app I wish I'd had on day one.

## Who could this help?

Anyone learning Spanish, especially Latin American or Chilean Spanish: students on an exchange year, learners preparing to live or study abroad, and people who don't know where to start improving their speaking. Chileno mode is the focus, but Neutral and Profesional modes make it useful for any Spanish learner.

## What it does

1. **Draw a topic card** and talk about it in Spanish for one minute (with a live transcript on desktop).
2. **Get AI feedback.** CachAI analyzes what you said and returns words that would have made you sound more natural, plus words you were clearly missing, each with a translation and an example sentence built from your own sentence.
3. **Keep what matters.** Pick which words to keep. They go straight into an Anki-style deck with spaced repetition (FSRS).

Also:

- **Three modes** for suggested words: Chileno, Neutral and Profesional.
- **Generate a list on anything**, e.g. history vocab before a museum trip with your class.
- **Track your progress:** premade topic groups to get started, stats, and recordings of every session. Listen to yourself from months ago and hear how far you've come.
- **Public and free to try:** works without an account. Optional passwordless sign-in (email magic link) keeps your deck across devices.

## How it's built

| Layer | Tech |
|---|---|
| Frontend | Next.js, React, TypeScript, plain CSS (mobile-first) |
| Backend | FastAPI + PostgreSQL |
| Speech | Web Speech API (es-CL) for the live transcript; faster-whisper on the server for the accurate transcript |
| AI analysis | Claude Sonnet 5.5, returning structured vocabulary feedback |
| Spaced repetition | FSRS (the algorithm modern Anki uses), with learning steps and daily limits |
| Auth | Passwordless email magic links (sent via Gmail) |
| Hosting | Self-hosted on my own VPS, using the `.xyz` domain provided by Ryze :) |

## How AI was used

I built CachAI solo, with Claude Code as my main coding tool. I used ElevenLabs to generate the voice for the demo video.

## Timeline and prior work

- **Started:** I started building CachAI on December 11.
- **What existed before:** the premade vocabulary lists and the visual style come from personal learning tools I made when I arrived in Chile to learn Spanish. The app itself (the code, the AI pipeline integration and the deck system) was built during the event window.

## Challenges

- **Prompting for useful feedback.** Getting the analysis right took a lot of trial and error.
- **Live transcription on mobile.** Mobile browsers don't allow live speech recognition and audio recording on the microphone at the same time. On desktop, CachAI shows a live transcript; on mobile, it records first and transcribes afterwards.
- **Stopping the transcriber from "fixing" my Spanish.** Speech-to-text models tend to correct mistakes before the text ever reaches the AI, which erases exactly the errors the feedback is supposed to catch.

## What I learned

- Browser speech and audio APIs have hard limits on mobile, and they shape the architecture more than you'd expect.
- Structured, tightly scoped prompts beat long ones. Feedback only got useful once the AI returned a short list in a fixed format.
- Scoping: one loop that works beats five half-finished features.

## What's next

- Improving the app by using it myself every day in Chile: seeing what I miss and what I don't need, and changing it based on that.
- Streaming transcription from my own server, so live text works on every device.
- If the tool helps real people and gains traction: growing beyond the Chilean dialect to other dialects and languages.
