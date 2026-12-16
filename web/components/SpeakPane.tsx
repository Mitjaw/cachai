import { useEffect, useRef, useState } from "react";
import { Mic, Square } from "lucide-react";
import { api, fmtClock, isGuest, Mode, Topic, TYPE_LABEL } from "@/lib/api";
import { prefetchPow, takePow } from "@/lib/pow";
import { liveTextEnabled, PREF_MODE } from "@/lib/prefs";
import { HARD_STOP_S, LiveReason, TARGET_S, useRecorder } from "@/lib/useRecorder";
import TopicReel from "./TopicReel";
import ModePicker from "./ModePicker";
import ParticleField from "./ParticleField";
import Logo from "./Logo";
import Wordmark from "./Wordmark";

const R = 58;
const CIRC = 2 * Math.PI * R;

const LIVE_NOTE: Record<Exclude<LiveReason, null>, string> = {
  disabled: "Live text is off (you can turn it on in Account).",
  unsupported: "Live text isn't supported in this browser.",
  insecure: "Live text needs a secure (HTTPS) connection.",
  blocked: "Speech recognition is blocked. On iPhone it needs Siri & Dictation turned on.",
  conflict: "This phone can't run live text and the recording at the same time, so live text is off.",
  stopped: "Live text kept stopping, so it's paused.",
  network: "Live text couldn't reach the browser's speech service.",
};

export default function SpeakPane({ onRecorded, busy, aiOff, ready }: {
  onRecorded: (sessionId: number) => void; busy: boolean; aiOff: string | null; ready: boolean;
}) {
  const [topics, setTopics] = useState<Topic[]>([]);
  const [topic, setTopic] = useState<Topic | null>(null);
  const [mode, setMode] = useState<Mode>("chileno");
  const [debug, setDebug] = useState(false);
  const rec = useRecorder();
  const transcriptRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const saved = localStorage.getItem(PREF_MODE) as Mode | null;
    if (saved) setMode(saved);
    setDebug(new URLSearchParams(location.search).has("debug"));
  }, []);
  useEffect(() => { if (ready) api.topics().then(setTopics).catch(() => {}); }, [ready]);
  // Guests: solve the anti-bot check in the background while a topic is shown.
  useEffect(() => { if (ready && topic && isGuest() && !aiOff) prefetchPow(); }, [ready, topic, aiOff]);

  useEffect(() => { localStorage.setItem(PREF_MODE, mode); }, [mode]);
  useEffect(() => {
    const el = transcriptRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [rec.finalText, rec.interim]);

  const recording = rec.phase === "recording";
  const working = rec.phase === "starting" || rec.phase === "uploading";
  const live = recording || rec.phase === "uploading";

  async function toggle() {
    if (recording) { rec.stop(); return; }
    if (working || busy || aiOff) return;
    const res = await rec.start(topic?.id ?? null, mode, {
      liveText: liveTextEnabled(),
      pow: () => (isGuest() ? takePow() : Promise.resolve(null)),
    });
    if (res) onRecorded(res.sessionId);
  }

  const t = Math.min(rec.elapsed, HARD_STOP_S);
  const inBuffer = t >= TARGET_S;
  const frac = t / HARD_STOP_S;
  const hasText = !!(rec.finalText || rec.interim);

  return (
    <section className={`pane pane-speak ${live ? "is-live" : ""}`} aria-label="Speak">
      <ParticleField active={recording} getAnalyser={rec.getAnalyser} level={rec.level} />
      <div className="speak-top">
        <span className="wordmark"><Logo size={30} /> <Wordmark /></span>
        <ModePicker mode={mode} onChange={setMode} disabled={recording || working} />
      </div>

      {!live && (
        <div className="speak-card">
          <TopicReel topics={topics} current={topic} onDrawn={setTopic} disabled={recording || working} />
        </div>
      )}

      <div className={`rec-stage ${live ? "on" : ""}`} aria-hidden={!live}>
        {topic && (
          <p className={`rec-prompt type-${topic.type}`}>
            <span className="rec-prompt-tab">{TYPE_LABEL[topic.type]}</span>
            {topic.prompt}
          </p>
        )}
        <div className="live" aria-live="polite">
          {rec.live === "on" ? (
            <div className="live-text" ref={transcriptRef}>
              {hasText ? <>{rec.finalText}{" "}<span className="live-interim">{rec.interim}</span></>
                : <span className="live-wait">Escuchando…</span>}
            </div>
          ) : (
            <div className="live-off">
              {hasText && <div className="live-text" ref={transcriptRef}>{rec.finalText}</div>}
              <p className="live-note">
                {rec.liveReason ? LIVE_NOTE[rec.liveReason] : ""} You'll get the full transcript after you stop.
              </p>
            </div>
          )}
        </div>
      </div>

      <div className="speak-controls">
        <div className={`timer ${recording ? "on" : ""} ${inBuffer ? "buffer" : ""}`}>
          {recording ? fmtClock(t) : working ? (rec.phase === "starting" ? "Starting…" : "Uploading…")
            : aiOff ? "AI feedback is paused" : topic ? "Tap and talk for a minute" : "Draw a topic first"}
          {recording && inBuffer && <span className="timer-note">Bonus time. Finish your thought</span>}
        </div>
        <button className={`mic ${recording ? "rec" : ""}`} onClick={toggle} disabled={working || busy || !topic || (!!aiOff && !recording)}
          aria-label={recording ? "Stop recording" : "Start recording"}
          style={{ ["--lvl" as string]: rec.level.toFixed(3) }}>
          <svg className="mic-ring" viewBox="0 0 132 132" aria-hidden="true">
            <circle className="mic-track" cx="66" cy="66" r={R} />
            <circle className="mic-buffer-track" cx="66" cy="66" r={R}
              strokeDasharray={`${CIRC / 3} ${CIRC}`} strokeDashoffset={-CIRC * 2 / 3} />
            {recording && (
              <circle className={`mic-progress ${inBuffer ? "buffer" : ""}`} cx="66" cy="66" r={R}
                strokeDasharray={`${CIRC * frac} ${CIRC}`} />
            )}
          </svg>
          <span className="mic-wave" aria-hidden="true" />
          <span className="mic-core">{recording ? <Square size={24} fill="currentColor" /> : <Mic size={34} strokeWidth={2.2} />}</span>
        </button>
        {rec.error && <p className="speak-error" role="alert">{rec.error}</p>}
        {aiOff && !rec.error && <p className="speak-note" role="status">{aiOff}</p>}
        {debug && rec.log.length > 0 && <pre className="debug-log">{rec.log.join("\n")}</pre>}
      </div>
    </section>
  );
}
