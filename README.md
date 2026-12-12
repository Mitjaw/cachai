I'm spending an exchange year in Valdivia, Chile. When I arrived, I struggled with Spanish, especially the very distinct Chilean Spanish. I started learning vocabulary with AI, which helped, but it took a lot of trial and error to figure out which words were worth learning, I often forgot words I had already learned, and I almost never got feedback on what I was missing. Nobody wants to correct you every two sentences on how to say something more naturally, especially if they already understand you.

So for the SourceHacks V1 hackathon, I built the app I wish I'd had on day one.

## What it does

CachAI turns one minute of speaking into the vocabulary you were missing.

- Draw a topic card and talk about it in Spanish for a minute (with a live transcript on desktop).
- AI analyzes what you said and returns words that would have made you sound more natural, plus words you were clearly missing, each with a translation and an example sentence built from your own sentence.
- Pick which words to keep. They go straight into an Anki-style deck with spaced repetition.
- Three modes for the suggested words: Chileno, Neutral and Profesional.
- Generate a list on anything, e.g. history vocab before a museum trip with your class.
- Track your progress: premade topic groups to get started, stats, and recordings of every session. Listen to yourself from months ago and hear how far you've come.

## How I built it

- Frontend: Next.js, mobile-first
- Backend: FastAPI + PostgreSQL, self-hosted on my own VPS
- Speech: Web Speech API (es-CL) for the live transcript; faster-whisper on the server for an accurate transcript
- AI: Claude Sonnet 5.5 analyzes the transcript and returns structured vocabulary feedback
- Spaced repetition: FSRS, the algorithm modern Anki uses

I built it mainly with Claude Code. The premade vocabulary lists and the visual style come from learning tools I made for myself before the hackathon, when I arrived in Chile.

## Challenges

- Writing good prompts for the analysis. I got there through a lot of trial and error.
- Live transcription: Mobile browsers don't allow live speech recognition and audio recording on the microphone at the same time. On desktop, CachAI shows a live transcript; on mobile, it records first and transcribes afterwards.
- Stopping the transcription model from "fixing" my Spanish before the text even reaches the AI. Otherwise the mistakes the feedback is supposed to catch disappear.

## What's next

- Improving the app by using it myself every day. I'll see what I miss and what I don't need, and change it based on that.
- Streaming transcription from my own server, so live text works on every device.
