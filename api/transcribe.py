"""faster-whisper transcription, progressive while the user is still talking.

The browser uploads MediaRecorder chunks every couple of seconds; they are
appended to one temp file. While recording, whenever >= STEP_S of
untranscribed audio has piled up, we transcribe from the last committed
point and commit every segment that ends more than TAIL_S before the end of
the audio. When the user stops, only the uncommitted tail is left.

Decoding goes through audio.decode (locked-down ffmpeg) and never reads more
than MAX_AUDIO_SECONDS, so an overlong upload costs at most that much CPU.
Nothing here logs transcript text.
"""
from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import audio
import config

log = logging.getLogger("transcribe")

MODEL_NAME = os.environ.get("WHISPER_MODEL", "base")
MODEL_DIR = os.environ.get("WHISPER_MODEL_DIR", "")  # baked into the image
BEAM = int(os.environ.get("WHISPER_BEAM", "1"))
THREADS = int(os.environ.get("WHISPER_THREADS", "3"))
STEP_S = 25.0
TAIL_S = 4.0
SR = audio.SR
# Priming whisper with fillers keeps hesitations ("eh", "este") in the
# transcript instead of smoothing them away; they are vocabulary signals.
FILLER_PROMPT = "Eh... este, o sea, mmm, ¿cómo se dice? Bueno, pucha, igual, like, also."

_executor = ThreadPoolExecutor(max_workers=1)  # one whisper job at a time
_model = None
_model_lock = threading.Lock()


class TooLong(Exception):
    pass


def model():
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel
            t = time.time()
            _model = WhisperModel(MODEL_DIR or MODEL_NAME, device="cpu", compute_type="int8",
                                  cpu_threads=THREADS, local_files_only=bool(MODEL_DIR))
            log.info("loaded whisper %s in %.1fs", MODEL_NAME, time.time() - t)
        return _model


@dataclass
class Progress:
    path: str
    family: str
    committed_s: float = 0.0
    parts: list[str] = field(default_factory=list)
    busy: bool = False
    finished: bool = False
    seconds_spent: float = 0.0
    audio_seconds: float = 0.0

    def text(self) -> str:
        return " ".join(p.strip() for p in self.parts if p.strip()).strip()


_progress: dict[int, Progress] = {}


def _transcribe_from(pr: Progress, final: bool) -> None:
    samples = audio.decode(pr.path, pr.family, config.MAX_AUDIO_SECONDS)
    total = len(samples) / SR
    pr.audio_seconds = total
    if total > config.MAX_AUDIO_SECONDS + 0.5:
        raise TooLong()
    start = pr.committed_s
    if total - start < (0.3 if final else STEP_S):
        return
    prompt = FILLER_PROMPT + " " + pr.text()[-200:]
    t = time.time()
    segments, _ = model().transcribe(
        samples[int(start * SR):], language="es", beam_size=BEAM, vad_filter=True,
        initial_prompt=prompt, condition_on_previous_text=True,
    )
    keep_until = total - start - TAIL_S
    committed_to = None
    for seg in segments:  # generator: decoding happens while iterating
        if final or seg.end <= keep_until:
            pr.parts.append(seg.text)
            committed_to = seg.end
        else:
            break
    if final:
        pr.committed_s = total
    elif committed_to is not None:
        pr.committed_s = start + committed_to
    pr.seconds_spent += time.time() - t
    log.info("transcribed %.1f->%.1fs of %.1fs (final=%s) in %.1fs",
             start, pr.committed_s, total, final, time.time() - t)


def register(session_id: int, path: str, family: str) -> None:
    _progress[session_id] = Progress(path, family)


def path_of(session_id: int) -> str | None:
    pr = _progress.get(session_id)
    return pr.path if pr else None


def queued() -> int:
    return len(_progress)


async def poke(session_id: int) -> None:
    """Called after every uploaded chunk: start a progressive round if due."""
    pr = _progress.get(session_id)
    if pr is None or pr.busy or pr.finished:
        return
    pr.busy = True
    try:
        await asyncio.get_running_loop().run_in_executor(_executor, _transcribe_from, pr, False)
    except TooLong:
        pass  # finish() reports it
    except Exception:
        log.exception("progressive transcription failed for session %s", session_id)
    finally:
        pr.busy = False


async def finish(session_id: int) -> tuple[str, float, float]:
    """Transcribe whatever is left and delete the audio, whatever happens.
    Returns (transcript, whisper seconds, real audio seconds)."""
    pr = _progress.get(session_id)
    if pr is None:
        raise RuntimeError("no audio for this session")
    pr.finished = True
    try:
        while pr.busy:  # let a running progressive round land first
            await asyncio.sleep(0.2)
        await asyncio.get_running_loop().run_in_executor(_executor, _transcribe_from, pr, True)
        return pr.text(), pr.seconds_spent, pr.audio_seconds
    finally:
        audio.remove(pr.path)
        _progress.pop(session_id, None)


def discard(session_id: int) -> None:
    pr = _progress.pop(session_id, None)
    if pr:
        pr.finished = True
        audio.remove(pr.path)


def warm() -> None:
    _executor.submit(model)
