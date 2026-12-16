/**
 * One tap → three things on the same mic:
 *   1. MediaRecorder: Opus/WebM mono ~48 kbps (MP4/AAC on Safari), sliced
 *      every 2 s and uploaded in order while recording, so the server can
 *      start transcribing before the user stops. Browser noise suppression
 *      and echo cancellation are off: they band-limit and gate the voice
 *      (Android switches to its 16 kHz "voice call" input with echo
 *      cancellation on). Auto gain stays on to keep levels sane.
 *   2. Web Speech API (es-CL, interim, continuous): live text, display only.
 *   3. An AnalyserNode for the level ring, and as a guard: on some Android
 *      builds the recogniser grabs the mic and the recorder gets silence.
 *      The recording always wins: live text is dropped, never the audio.
 *
 * Why live text used to be missing: recognition was started after two
 * awaits (getUserMedia, session create), which loses the user gesture iOS
 * Safari wants; it wasn't restarted reliably after silences; and on short
 * phones the transcript area had ~0 px of height. Now: started inside the
 * tap (except on Android, where it starts after the recorder so the
 * recorder gets the mic first), restarted with backoff, and the layout
 * makes room while recording.
 *
 * Live text (2.) only runs when the user turned it on in settings: the
 * browser's speech service may send audio to its vendor (Google in Chrome).
 *
 * The recording is also kept in this browser (IndexedDB) so History can play
 * it back; the server deletes its copy right after transcription.
 *
 * Timeline: counts up to 1:00, then a 15 s buffer, hard stop at 1:15 (the
 * server rejects anything longer than 75 s of real audio).
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, Mode, PowSolution } from "./api";
import { saveRecording } from "./localAudio";

export const TARGET_S = 60;
export const HARD_STOP_S = 74;
const SLICE_MS = 2000;
const BITRATE = 48000;

type Phase = "idle" | "starting" | "recording" | "uploading" | "error";
/** on: text is flowing or expected · off: see liveReason */
export type LiveState = "on" | "off";
export type LiveReason = "disabled" | "unsupported" | "insecure" | "blocked" | "conflict" | "stopped" | "network" | null;

function pickMime(): string {
  if (typeof MediaRecorder === "undefined") return "";
  const prefs = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4;codecs=mp4a.40.2", "audio/mp4", "audio/aac"];
  return prefs.find((m) => MediaRecorder.isTypeSupported(m)) ?? "";
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function getSR(): any {
  if (typeof window === "undefined") return null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const w = window as any;
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

const isAndroid = () => typeof navigator !== "undefined" && /Android/i.test(navigator.userAgent);
const norm = (t: string) => t.trim().toLowerCase();

export function useRecorder() {
  const [phase, setPhase] = useState<Phase>("idle");
  const [elapsed, setElapsed] = useState(0);
  const [finalText, setFinalText] = useState("");
  const [interim, setInterim] = useState("");
  const [live, setLive] = useState<LiveState>("on");
  const [liveReason, setLiveReason] = useState<LiveReason>(null);
  const [level, setLevel] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [log, setLog] = useState<string[]>([]);

  const r = useRef<{
    stream?: MediaStream; rec?: MediaRecorder; sr?: any; ctx?: AudioContext; an?: AnalyserNode; raf?: number;
    sessionId?: number; seq: number; chain: Promise<void>; t0: number; stopping: boolean; live: boolean;
    prevFinals: string; curFinals: string; lastLoud: number; lastSpeech: number; timer?: number; uploadFailed: boolean;
    srStartedAt: number; quickEnds: number; restartTimer?: number; blobs: Blob[];
    resolveDone?: (v: { sessionId: number } | null) => void;
  }>({ seq: 0, chain: Promise.resolve(), t0: 0, stopping: false, live: true, prevFinals: "", curFinals: "",
       lastLoud: 0, lastSpeech: 0, uploadFailed: false, srStartedAt: 0, quickEnds: 0, blobs: [] });

  const note = useCallback((m: string) => {
    setLog((l) => [...l.slice(-30), `${new Date().toLocaleTimeString()} ${m}`]);
  }, []);

  const liveOff = useCallback((reason: Exclude<LiveReason, null>) => {
    const s = r.current;
    if (!s.live) return;
    s.live = false;
    setLive("off");
    setLiveReason(reason);
    setInterim("");
    note(`live off: ${reason}`);
    if (s.restartTimer) window.clearTimeout(s.restartTimer);
    try { s.sr?.abort(); } catch {}
    s.sr = undefined;
  }, [note]);

  const cleanup = useCallback(() => {
    const s = r.current;
    if (s.timer) window.clearInterval(s.timer);
    if (s.restartTimer) window.clearTimeout(s.restartTimer);
    if (s.raf) cancelAnimationFrame(s.raf);
    try { s.sr?.abort(); } catch {}
    s.sr = undefined;
    s.stream?.getTracks().forEach((t) => t.stop());
    s.ctx?.close().catch(() => {});
    s.ctx = undefined;
    s.an = undefined;
    setLevel(0);
  }, []);

  useEffect(() => cleanup, [cleanup]);

  const upload = (blob: Blob) => {
    const s = r.current;
    const seq = s.seq++;
    const id = s.sessionId!;
    s.chain = s.chain.then(async () => {
      for (let attempt = 0; attempt < 4; attempt++) {
        try { await api.chunk(id, seq, blob); return; }
        catch { await new Promise((res) => setTimeout(res, 600 * (attempt + 1))); }
      }
      s.uploadFailed = true;
    });
  };

  /** Create and start a recogniser. Safe to call again for a restart. */
  const startSpeech = useCallback(() => {
    const SR = getSR();
    const s = r.current;
    if (!s.live || s.stopping) return;
    const sr = new SR();
    sr.lang = "es-CL";
    sr.interimResults = true;
    sr.continuous = true;
    sr.maxAlternatives = 1;
    sr.onstart = () => note("sr start");
    sr.onresult = (e: any) => {
      // Rebuild from the whole result list of this recogniser run. Android
      // Chrome repeats the text so far inside each new final result; a final
      // that extends the previous one replaces it instead of appending.
      const finals: string[] = [];
      let inter = "";
      for (let i = 0; i < e.results.length; i++) {
        const t = e.results[i][0].transcript.trim();
        if (!t) continue;
        if (e.results[i].isFinal) {
          const last = finals[finals.length - 1];
          if (last && norm(t).startsWith(norm(last))) finals[finals.length - 1] = t;
          else if (!last || !norm(last).startsWith(norm(t))) finals.push(t);
        } else inter += (inter ? " " : "") + t;
      }
      s.curFinals = finals.join(" ");
      s.lastSpeech = performance.now();
      s.quickEnds = 0;
      setFinalText((s.prevFinals + " " + s.curFinals).trim());
      setInterim(inter);
    };
    sr.onerror = (e: any) => {
      note(`sr error: ${e.error}`);
      if (e.error === "not-allowed" || e.error === "service-not-allowed") liveOff("blocked");
      else if (e.error === "audio-capture") liveOff("conflict");
      else if (e.error === "language-not-supported") liveOff("unsupported");
      else if (e.error === "network") liveOff("network");
      // no-speech / aborted: onend restarts
    };
    // Recognition ends on its own after silences (and every ~60 s on
    // Chrome). Keep it going while recording, with a short delay; if it
    // keeps dying straight away, give up rather than loop.
    sr.onend = () => {
      note("sr end");
      if (s.sr !== sr) return;
      s.prevFinals = (s.prevFinals + " " + s.curFinals).trim();
      s.curFinals = "";
      setInterim("");
      if (s.stopping || !s.live) return;
      const quick = performance.now() - s.srStartedAt < 1500;
      s.quickEnds = quick ? s.quickEnds + 1 : 0;
      if (s.quickEnds >= 5) { liveOff("stopped"); return; }
      s.restartTimer = window.setTimeout(() => {
        if (s.sr !== sr || s.stopping || !s.live) return;
        try { s.srStartedAt = performance.now(); sr.start(); }
        catch { s.sr = undefined; startSpeech(); }
      }, quick ? 400 * s.quickEnds : 150);
    };
    s.sr = sr;
    try { s.srStartedAt = performance.now(); sr.start(); }
    catch (e: any) { note(`sr start failed: ${e?.name}`); liveOff("blocked"); }
  }, [liveOff, note]);

  const meter = (stream: MediaStream) => {
    const s = r.current;
    try {
      const ctx: AudioContext = s.ctx ?? new (window.AudioContext || (window as any).webkitAudioContext)();
      const src = ctx.createMediaStreamSource(stream);
      const an = ctx.createAnalyser();
      an.fftSize = 512;
      an.smoothingTimeConstant = 0.72;
      src.connect(an);
      s.ctx = ctx;
      s.an = an;
      // iOS creates the context suspended when it isn't made directly in the
      // tap handler (we awaited getUserMedia first).
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
      const buf = new Float32Array(an.fftSize);
      let smooth = 0;
      const tick = () => {
        an.getFloatTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
        const rms = Math.sqrt(sum / buf.length);
        smooth = smooth * 0.8 + Math.min(1, rms * 6) * 0.2;
        setLevel(smooth);
        const now = performance.now();
        if (rms > 0.01) s.lastLoud = now;
        // Guard: the recogniser hears speech but the recorder's stream is silent.
        if (ctx.state === "running" && s.live && s.sr && now - s.t0 > 4000 && now - s.lastSpeech < 1500 && now - s.lastLoud > 4000) {
          liveOff("conflict");
        }
        s.raf = requestAnimationFrame(tick);
      };
      s.raf = requestAnimationFrame(tick);
    } catch { /* level ring is optional */ }
  };

  const stop = useCallback(() => {
    const s = r.current;
    if (s.stopping || !s.rec) return;
    s.stopping = true;
    setPhase("uploading");
    setInterim("");
    if (s.restartTimer) window.clearTimeout(s.restartTimer);
    try { s.sr?.stop(); } catch {}
    if (s.rec.state !== "inactive") s.rec.stop(); // final dataavailable, then onstop
  }, []);

  const start = useCallback(async (
    topicId: number | null, mode: Mode,
    opts: { liveText: boolean; pow: () => Promise<PowSolution | null> },
  ): Promise<{ sessionId: number } | null> => {
    const s = r.current;
    setError(null); setLog([]);
    setFinalText(""); setInterim(""); setElapsed(0);
    Object.assign(s, { stopping: false, live: true, prevFinals: "", curFinals: "", lastSpeech: 0, quickEnds: 0, sr: undefined, blobs: [] });
    setLive("on"); setLiveReason(null);
    if (!opts.liveText) { s.live = false; setLive("off"); setLiveReason("disabled"); }
    else if (!window.isSecureContext) { s.live = false; setLive("off"); setLiveReason("insecure"); }
    else if (!getSR()) { s.live = false; setLive("off"); setLiveReason("unsupported"); }

    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setError("This browser can't record audio here. It needs HTTPS and a recent Chrome or Safari.");
      setPhase("error");
      return null;
    }
    setPhase("starting");
    // Inside the tap, before any await: the AudioContext (so iOS doesn't
    // start it suspended) and, except on Android, speech recognition (iOS
    // Safari only starts it from a user gesture).
    try { s.ctx = new (window.AudioContext || (window as any).webkitAudioContext)(); } catch { s.ctx = undefined; }
    const earlySR = s.live && !isAndroid();
    if (earlySR) startSpeech();

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: { ideal: 1 }, sampleRate: { ideal: 48000 },
          echoCancellation: false, noiseSuppression: false, autoGainControl: true,
        },
      });
    } catch (e: any) {
      s.stopping = true;
      cleanup();
      setError(e?.name === "NotAllowedError"
        ? "Microphone access is blocked. Allow it in the browser's site settings and try again."
        : "No microphone found.");
      setPhase("error");
      return null;
    }
    const track = stream.getAudioTracks()[0];
    // iOS mutes the recorder's track when another capture takes the mic.
    track?.addEventListener("mute", () => { note("track muted"); if (s.live && s.sr) liveOff("conflict"); });

    const mime = pickMime();
    let id: number;
    try {
      const pow = await opts.pow();
      id = (await api.createSession(topicId, mode, mime || "audio/webm", pow)).id;
    } catch (e) {
      s.stopping = true;
      stream.getTracks().forEach((t) => t.stop());
      cleanup();
      setError(e instanceof ApiError ? e.message : "Couldn't reach the server. Check the connection and try again.");
      setPhase("error");
      return null;
    }
    Object.assign(s, { stream, sessionId: id, seq: 0, chain: Promise.resolve(), lastLoud: performance.now(), uploadFailed: false });
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: BITRATE } : { audioBitsPerSecond: BITRATE });
    s.rec = rec;
    rec.ondataavailable = (e) => { if (e.data && e.data.size > 0) { s.blobs.push(e.data); upload(e.data); } };

    const done = new Promise<{ sessionId: number } | null>((resolve) => { s.resolveDone = resolve; });
    rec.onstop = async () => {
      const duration = (performance.now() - s.t0) / 1000;
      const liveText = (s.prevFinals + " " + s.curFinals).trim();
      cleanup();
      await s.chain;
      if (s.uploadFailed) {
        setError("Part of the recording didn't upload. Check the connection and record again.");
        setPhase("error");
        s.resolveDone?.(null);
        return;
      }
      saveRecording(id, new Blob(s.blobs, { type: rec.mimeType || mime || "audio/webm" }));
      s.blobs = [];
      try {
        await api.finish(id, Math.min(duration, HARD_STOP_S), liveText);
        setPhase("idle");
        s.resolveDone?.({ sessionId: id });
      } catch {
        setError("Couldn't finish the upload. Try again.");
        setPhase("error");
        s.resolveDone?.(null);
      }
    };

    rec.start(SLICE_MS);
    s.t0 = performance.now();
    setPhase("recording");
    meter(stream);
    if (s.live && !earlySR) startSpeech();
    s.timer = window.setInterval(() => {
      const t = (performance.now() - s.t0) / 1000;
      setElapsed(t);
      if (t >= HARD_STOP_S) stop();
    }, 200);
    return done;
  }, [cleanup, stop, startSpeech, liveOff, note]);

  const reset = useCallback(() => { setPhase("idle"); setError(null); setFinalText(""); setInterim(""); setElapsed(0); }, []);

  /** The live AnalyserNode while recording (for visuals), else undefined. */
  const getAnalyser = useCallback(() => r.current.an, []);

  return { phase, elapsed, finalText, interim, live, liveReason, level, error, log, start, stop, reset, getAnalyser };
}
