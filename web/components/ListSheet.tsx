/**
 * "What do you want to learn?" → Claude builds a vocabulary list → preview
 * (same rows as the post-speaking feedback, all ticked) → Create list.
 */
import { useEffect, useRef, useState } from "react";
import { Mic, Pencil, RotateCcw, Sparkles, Square, X } from "lucide-react";
import { addedMsg, api, FeedbackItem, GeneratedList, isGuest, Mode, MODE_LABEL } from "@/lib/api";
import { prefetchPow, takePow } from "@/lib/pow";
import { liveTextEnabled, PREF_MODE } from "@/lib/prefs";
import { WordItem } from "./FeedbackSheet";
import DotMatrix from "./DotMatrix";

const SIZES = [10, 20, 30, 50];
const MODES: Mode[] = ["chileno", "neutral", "profesional"];
const STAGES = ["Picking the words people really use…", "Writing example sentences…", "Checking your deck…"];

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const getSR = (): any => (typeof window === "undefined" ? null : (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition || null);

type Step = "input" | "generating" | "preview" | "error";

export default function ListSheet({ onClose, onCreated, guestMax, aiOff }: {
  onClose: () => void; onCreated: (groupId: number, msg: string) => void; guestMax: number; aiOff: string | null;
}) {
  const [step, setStep] = useState<Step>("input");
  const [topic, setTopic] = useState("");
  const [mode, setMode] = useState<Mode>("chileno");
  const [size, setSize] = useState(20);
  const [list, setList] = useState<GeneratedList | null>(null);
  const [name, setName] = useState("");
  const [checked, setChecked] = useState<boolean[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [stage, setStage] = useState(0);
  const [listening, setListening] = useState(false);
  const [srOk, setSrOk] = useState(false);
  const sr = useRef<any>(null);
  const reqId = useRef(0);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const m = localStorage.getItem(PREF_MODE) as Mode | null;
    if (m && MODES.includes(m)) setMode(m);
    // Dictation uses the browser's speech service: only when the user opted in.
    setSrOk(liveTextEnabled() && !!getSR() && window.isSecureContext);
    if (isGuest() && !aiOff) prefetchPow();
    return () => { try { sr.current?.abort(); } catch {} };
  }, []);

  // rotate the sub-label while Claude works
  useEffect(() => {
    if (step !== "generating") return;
    setStage(0);
    const t = window.setInterval(() => setStage((s) => Math.min(STAGES.length - 1, s + 1)), 6000);
    return () => window.clearInterval(t);
  }, [step]);

  function dictate() {
    if (listening) { try { sr.current?.stop(); } catch {} return; }
    const SR = getSR();
    if (!SR) return;
    const rec = new SR();
    rec.lang = "es-CL";
    rec.interimResults = true;
    rec.continuous = false;
    const before = topic;
    rec.onresult = (e: any) => {
      let txt = "";
      for (let i = 0; i < e.results.length; i++) txt += e.results[i][0].transcript;
      setTopic((before ? before + " " : "") + txt.trim());
    };
    rec.onend = () => { setListening(false); input.current?.focus(); };
    rec.onerror = () => setListening(false);
    sr.current = rec;
    try { rec.start(); setListening(true); } catch { setListening(false); }
  }

  async function generate() {
    const t = topic.trim();
    if (!t) return;
    try { sr.current?.abort(); } catch {}
    setErr(null); setStep("generating");
    const id = ++reqId.current;
    try {
      const res = await api.generateList(t, mode, size, isGuest() ? await takePow() : null);
      if (id !== reqId.current) return;
      setList(res); setName(res.name); setChecked(res.items.map(() => true)); setStep("preview");
    } catch (e: any) {
      if (id !== reqId.current) return;
      setErr(e.message || "Something went wrong."); setStep("error");
    }
  }

  async function create() {
    if (!list) return;
    const items: FeedbackItem[] = list.items.filter((_, i) => checked[i]);
    setSaving(true); setErr(null);
    try {
      const res = await api.createList(name.trim() || list.name, items);
      onCreated(res.group_id, addedMsg(res.created, res.linked));
    } catch (e: any) { setErr(`Couldn't create the list: ${e.message}`); }
    finally { setSaving(false); }
  }

  const n = checked.filter(Boolean).length;
  const inDeck = list?.items.filter((it, i) => checked[i] && it.existing_card_id).length ?? 0;

  return (
    <div className="sheet-backdrop" role="dialog" aria-modal="true" aria-label="New vocabulary list">
      <div className="sheet list-sheet">
        <div className="sheet-head">
          {step === "preview" ? (
            <label className="list-name">
              <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} aria-label="List name" />
              <Pencil size={15} aria-hidden="true" />
            </label>
          ) : (
            <h2 className="sheet-title">{step === "generating" ? "One moment" : step === "error" ? "That didn't work" : "What do you want to learn?"}</h2>
          )}
          <button className="icon-btn" onClick={() => { reqId.current++; onClose(); }} aria-label="Close"><X size={18} /></button>
        </div>

        {step === "input" && (
          <form className="list-form" onSubmit={(e) => { e.preventDefault(); generate(); }}>
            <div className={`topic-field ${listening ? "listening" : ""}`}>
              <input ref={input} value={topic} onChange={(e) => setTopic(e.target.value)} maxLength={200}
                placeholder={listening ? "Escuchando…" : "A topic, in any language"} aria-label="Topic" autoFocus enterKeyHint="go" />
              {srOk && (
                <button type="button" className={`field-mic ${listening ? "on" : ""}`} onClick={dictate}
                  aria-label={listening ? "Stop dictation" : "Dictate the topic"}>
                  {listening ? <Square size={13} fill="currentColor" /> : <Mic size={17} />}
                </button>
              )}
            </div>

            <div className="opt">
              <span className="opt-label">Tone</span>
              <div className="segmented">
                {MODES.map((m) => (
                  <button type="button" key={m} className={mode === m ? "active" : ""} onClick={() => setMode(m)}>{MODE_LABEL[m]}</button>
                ))}
              </div>
            </div>
            <div className="opt">
              <span className="opt-label">Words</span>
              <div className="segmented">
                {SIZES.map((s) => (
                  <button type="button" key={s} className={size === s ? "active" : ""} onClick={() => setSize(s)}
                    disabled={isGuest() && s > guestMax} title={isGuest() && s > guestMax ? "Sign in for bigger lists" : undefined}>{s}</button>
                ))}
              </div>
            </div>

            {aiOff && <p className="speak-note" role="status">{aiOff}</p>}
            <button type="submit" className={`gen-btn ${topic.trim() && !aiOff ? "ready" : ""}`} disabled={!topic.trim() || !!aiOff}>
              <span className="gen-btn-label"><Sparkles size={18} /> Generate</span>
            </button>
            <p className="ai-disclaimer">AI-generated lists can be wrong. Check words you're unsure about.</p>
          </form>
        )}

        {step === "generating" && (
          <div className="stage">
            <DotMatrix label="Building your list" />
            <p className="stage-sub" aria-live="polite">{STAGES[stage]}</p>
            <p className="stage-topic">“{topic.trim()}” · {MODE_LABEL[mode]} · {size} words</p>
          </div>
        )}

        {step === "error" && (
          <div className="stage stage-error">
            <p>{err}</p>
            <button className="ghost-btn" onClick={() => setStep("input")}><RotateCcw size={14} /> Back</button>
          </div>
        )}

        {step === "preview" && list && (
          <>
            <p className="sheet-lead">
              {list.items.length} words for “{topic.trim()}” · {MODE_LABEL[mode]}. Untick anything you don't want.
              {inDeck > 0 && <> {inDeck} {inDeck === 1 ? "is" : "are"} already in your deck and will be linked, not duplicated.</>}
            </p>
            <p className="ai-disclaimer">AI feedback can be wrong.</p>
            <div className="fb-list">
              {list.items.map((it, i) => (
                <WordItem key={i} item={it} checked={!!checked[i]}
                  onToggle={() => setChecked((c) => c.map((v, j) => (j === i ? !v : v)))} />
              ))}
            </div>
            {err && <p className="speak-error" role="alert">{err}</p>}
            <div className="sheet-foot">
              <button className="primary-btn" onClick={create} disabled={saving || n === 0 || !name.trim()}>
                {saving ? "Creating…" : n === 0 ? "Select words to add" : `Create list · ${n} ${n === 1 ? "word" : "words"}`}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
