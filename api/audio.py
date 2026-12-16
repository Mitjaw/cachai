"""Audio intake: container whitelist by magic bytes, a locked-down ffmpeg,
and the real duration measured from decoded samples (never the client's
claim). Files live in a tmpfs under random names and are deleted as soon
as transcription is done."""
from __future__ import annotations

import os
import secrets
import subprocess
from pathlib import Path

import numpy as np

import config

SR = 16000

# declared MIME family → (file extension, ffmpeg demuxer forced with -f)
CONTAINERS = {
    "webm": ("webm", "matroska"),
    "mp4": ("m4a", "mov"),
    "ogg": ("ogg", "ogg"),
}
ALLOWED_MIMES = {
    "audio/webm": "webm", "audio/webm;codecs=opus": "webm",
    "audio/mp4": "mp4", "audio/mp4;codecs=mp4a.40.2": "mp4", "audio/aac": "mp4", "audio/x-m4a": "mp4",
    "audio/ogg": "ogg", "audio/ogg;codecs=opus": "ogg",
}


def family_for_mime(mime: str) -> str | None:
    return ALLOWED_MIMES.get((mime or "").replace(" ", "").lower())


def sniff(head: bytes) -> str | None:
    """Container family from the first bytes of the upload."""
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if head[4:8] == b"ftyp":
        return "mp4"
    if head[:4] == b"OggS":
        return "ogg"
    return None


def new_path(family: str) -> Path:
    d = Path(config.AUDIO_TMP_DIR)
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    return d / f"{secrets.token_hex(16)}.{CONTAINERS[family][0]}"


# CPU seconds, address space and no file writes for the ffmpeg child
# (prlimit from util-linux; avoids preexec_fn, which isn't thread-safe).
PRLIMIT = ["prlimit", "--cpu=60", f"--as={1 << 30}", "--fsize=0", "--"]


def decode(path: str, family: str, max_seconds: float) -> np.ndarray:
    """Decode at most max_seconds (+1 to detect overlong files) to 16 kHz mono
    float32. Only the expected demuxer, the three audio codecs browsers record
    in, and local files are allowed, so a hostile upload can't steer ffmpeg
    into other parsers, protocols or network access."""
    demux = CONTAINERS[family][1]
    args = PRLIMIT + [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "quiet",
        "-protocol_whitelist", "file,pipe", "-format_whitelist", "matroska,webm,mov,mp4,m4a,ogg",
        "-codec_whitelist", "opus,aac,vorbis,pcm_s16le",
        "-f", demux, "-t", f"{max_seconds + 1:.1f}", "-i", path,
        "-vn", "-sn", "-dn", "-f", "s16le", "-ac", "1", "-ar", str(SR), "pipe:1",
    ]
    out = subprocess.run(args, capture_output=True, timeout=60,
                         env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")}).stdout
    return np.frombuffer(out, np.int16).astype(np.float32) / 32768.0


def remove(path: str | Path | None) -> None:
    if path:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass


def sweep(max_age_s: float = 900) -> int:
    """Delete stray files (abandoned recordings) older than max_age_s."""
    import time
    d = Path(config.AUDIO_TMP_DIR)
    if not d.exists():
        return 0
    n = 0
    for p in d.iterdir():
        try:
            if time.time() - p.stat().st_mtime > max_age_s:
                p.unlink(missing_ok=True)
                n += 1
        except OSError:
            pass
    return n
