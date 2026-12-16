import { useEffect, useState } from "react";
import { Check, ChevronDown, RotateCcw, X } from "lucide-react";
import { addedMsg, api, FeedbackItem, MODE_LABEL, Session } from "@/lib/api";
import DotMatrix from "./DotMatrix";

const STAGES: Record<string, string> = {
  recording: "Uploading the recording…",
  transcribing: "Writing out what you said…",
  analyzing: "Picking your words…",
};

export function WordItem({ item, checked, onToggle }: { item: FeedbackItem; checked?: boolean; onToggle?: () => void }) {
  const selectable = onToggle !== undefined;
  const Tag = selectable ? "label" : "div";
  return (
    <Tag className={`fb-item ${selectable && !checked ? "off" : ""}`}>
      {selectable && (
        <span className="fb-check">
          <input type="checkbox" checked={checked} onChange={onToggle} />
          <span className="fb-box"><Check size={14} strokeWidth={3} /></span>
        </span>
      )}
      <span className="fb-body">
        <span className="fb-head">
          <span className="fb-es">{item.es}</span>
          {item.is_chilenismo && <span className="pill pill-chile">chilenismo</span>}
          {item.existing_card_id && <span className="pill pill-deck">already in your deck{item.existing_learned ? " · learned" : ""}</span>}
        </span>
        <span className="fb-en">{item.en}{item.de && <span className="fb-de"> · {item.de}</span>}</span>
        <span className="fb-ex-es">„{item.example_es}“</span>
        <span className="fb-ex-en">{item.example_en}</span>
      </span>
    </Tag>
  );
}

export default function FeedbackSheet({ sessionId, onClose, onSaved }: { sessionId: number; onClose: () => void; onSaved: (msg: string) => void }) {
  const [s, setS] = useState<Session | null>(null);
  const [checked, setChecked] = useState<boolean[]>([]);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<{ created: number; linked: number } | null>(null);
  const [showTranscript, setShowTranscript] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [poll, setPoll] = useState(0);

  useEffect(() => {
    let alive = true;
    let timer: number;
    const load = async () => {
      try {
        const x = await api.session(sessionId);
        if (!alive) return;
        setS(x);
        if (x.status === "ready" && x.feedback) setChecked((c) => (c.length ? c : x.feedback!.items.map(() => true)));
        if (["recording", "transcribing", "analyzing"].includes(x.status)) timer = window.setTimeout(load, 1000);
      } catch {
        if (alive) timer = window.setTimeout(load, 2500);
      }
    };
    load();
    return () => { alive = false; window.clearTimeout(timer); };
  }, [sessionId, poll]);

  async function save() {
    if (!s?.feedback) return;
    setSaving(true); setErr(null);
    try {
      const sel = checked.map((c, i) => (c ? i : -1)).filter((i) => i >= 0);
      const res = await api.save(sessionId, sel);
      setSaved(res);
      onSaved(addedMsg(res.created, res.linked));
    } catch (e: any) {
      setErr(`Couldn't save: ${e.message}`);
    } finally { setSaving(false); }
  }

  async function retry() {
    setErr(null);
    try { await api.retry(sessionId); setPoll((p) => p + 1); } catch (e: any) { setErr(e.message); }
  }

  const items = s?.feedback?.items ?? [];
  const n = checked.filter(Boolean).length;
  const pending = !s || ["recording", "transcribing", "analyzing"].includes(s.status);
  const transcript = s?.transcript ?? s?.live_transcript ?? "";

  return (
    <div className="sheet-backdrop" role="dialog" aria-modal="true" aria-label="Your words">
      <div className="sheet">
        <div className="sheet-head">
          <div>
            <h2 className="sheet-title">{saved ? "Added to your deck" : pending ? "One moment" : s?.status === "error" ? "Something went wrong" : "Your words"}</h2>
            {s?.topic.title && <p className="sheet-sub">{s.topic.title} · {MODE_LABEL[s.mode]}</p>}
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>

        {pending && (
          <div className="stage">
            <DotMatrix label={STAGES[s?.status ?? "recording"]} />
          </div>
        )}

        {s?.status === "error" && (
          <div className="stage stage-error">
            <p>{s.error}</p>
            {s.can_retry && <button className="ghost-btn" onClick={retry}><RotateCcw size={14} /> Try again</button>}
          </div>
        )}

        {(s?.status === "ready" || s?.status === "saved") && !saved && items.length > 0 && (
          <>
            <p className="sheet-lead">Untick anything you already know.</p>
            <p className="ai-disclaimer">AI feedback can be wrong. Check words you're unsure about.</p>
            <div className="fb-list">
              {items.map((it, i) => (
                <WordItem key={i} item={it} checked={!!checked[i]}
                  onToggle={s.status === "ready" ? () => setChecked((c) => c.map((v, j) => (j === i ? !v : v))) : undefined} />
              ))}
            </div>
          </>
        )}

        {saved && (
          <div className="saved-note">
            <p>
              {saved.created > 0 && <>{saved.created} new {saved.created === 1 ? "card" : "cards"}</>}
              {saved.created > 0 && saved.linked > 0 && ", "}
              {saved.linked > 0 && <>{saved.linked} already in your deck, linked</>}
              . They're in Sessions under <b>{s?.topic.title ?? "Sesión"}</b> and join today's study queue.
            </p>
          </div>
        )}

        {transcript && !pending && (
          <div className="transcript-box">
            <button className="transcript-toggle" onClick={() => setShowTranscript((v) => !v)} aria-expanded={showTranscript}>
              What you said <ChevronDown size={14} className={showTranscript ? "rot" : ""} />
            </button>
            {showTranscript && <p className="transcript-text">{transcript}</p>}
          </div>
        )}

        {err && <p className="speak-error" role="alert">{err}</p>}

        <div className="sheet-foot">
          {saved || s?.status === "saved" ? (
            <button className="primary-btn" onClick={onClose}>Done</button>
          ) : s?.status === "ready" ? (
            <button className="primary-btn" onClick={save} disabled={saving || n === 0}>
              {saving ? "Adding…" : n === 0 ? "Select words to add" : `Add ${n} ${n === 1 ? "word" : "words"} to deck`}
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}
