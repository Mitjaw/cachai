"""faster-whisper transcription, progressive while the user is still talking.

The phone uploads MediaRecorder chunks every couple of seconds; they are
appended to one file (the stored recording, compressed as recorded). While
recording, whenever >= STEP_S of untranscribed audio has piled up, we
transcribe from the last committed point and commit every whisper segment
that ends more than TAIL_S before the end of the audio — whisper segments end
at phrase boundaries, so cuts never fall mid-word. The tail is redone in the
next round. When the user stops, only the uncommitted tail is left, which keeps
the wait after the recording short even with the `small` model
(measured ~1x realtime on this 4-core Neoverse box).

Audio is decoded with the ffmpeg CLI instead of PyAV: av 19 is incompatible
with faster-whisper 1.2.1, and ffmpeg reads both WebM/Opus (Chrome) and
MP4/AAC (Safari) the same way.
"""
from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np

log = logging.getLogger("transcribe")

MODEL_NAME = os.environ.get("WHISPER_MODEL", "small")
BEAM = int(os.environ.get("WHISPER_BEAM", "1"))
THREADS = int(os.environ.get("WHISPER_THREADS", "3"))
STEP_S = 25.0
TAIL_S = 4.0
SR = 16000
# Priming whisper with fillers makes it keep hesitations ("eh", "este") in the
# transcript instead of smoothing them away — they are vocabulary signals.
FILLER_PROMPT = "Eh... este, o sea, mmm, ¿cómo se dice? Bueno, pucha, igual, like, also."

_executor = ThreadPoolExecutor(max_workers=1)  # one whisper job at a time
_model = None
_model_lock = threading.Lock()


def model():
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel
            t = time.time()
            _model = WhisperModel(MODEL_NAME, device="cpu", compute_type="int8",
                                  cpu_threads=THREADS)
            log.info("loaded whisper %s in %.1fs", MODEL_NAME, time.time() - t)
        return _model


def decode(path: str) -> np.ndarray:
    # A file that is still being appended to may end mid-frame; ffmpeg decodes
    # what it can and complains on stderr, which is fine.
    raw = subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "quiet", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
        capture_output=True,
    ).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


@dataclass
class Progress:
    path: str
    committed_s: float = 0.0
    parts: list[str] = field(default_factory=list)
    busy: bool = False
    finished: bool = False
    seconds_spent: float = 0.0

    def text(self) -> str:
        return " ".join(p.strip() for p in self.parts if p.strip()).strip()


_progress: dict[int, Progress] = {}


def _transcribe_from(pr: Progress, final: bool) -> None:
    audio = decode(pr.path)
    total = len(audio) / SR
    start = pr.committed_s
    if total - start < (0.3 if final else STEP_S):
        return
    prompt = FILLER_PROMPT + " " + pr.text()[-200:]
    t = time.time()
    segments, _ = model().transcribe(
        audio[int(start * SR):], language="es", beam_size=BEAM, vad_filter=True,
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
    log.info("transcribed %s %.1f->%.1fs of %.1fs (final=%s) in %.1fs",
             pr.path, start, pr.committed_s, total, final, time.time() - t)


async def poke(session_id: int, path: str) -> None:
    """Called after every uploaded chunk: start a progressive round if due."""
    pr = _progress.setdefault(session_id, Progress(path))
    if pr.busy or pr.finished:
        return
    pr.busy = True
    try:
        await asyncio.get_running_loop().run_in_executor(_executor, _transcribe_from, pr, False)
    except Exception:
        log.exception("progressive transcription failed for session %s", session_id)
    finally:
        pr.busy = False


async def finish(session_id: int, path: str) -> tuple[str, float]:
    """Transcribe whatever is left. Returns (transcript, whisper seconds)."""
    pr = _progress.setdefault(session_id, Progress(path))
    pr.finished = True
    while pr.busy:  # let a running progressive round land first
        await asyncio.sleep(0.2)
    await asyncio.get_running_loop().run_in_executor(_executor, _transcribe_from, pr, True)
    _progress.pop(session_id, None)
    return pr.text(), pr.seconds_spent


def warm() -> None:
    _executor.submit(model)
