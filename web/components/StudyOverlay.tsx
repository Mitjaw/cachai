"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { api, StudyNext } from "@/lib/api";
import { CardBack, CardFace } from "./Flashcard";

const RATINGS = [
  { key: "again", label: "Again", cls: "rating-again" },
  { key: "hard", label: "Hard", cls: "rating-hard" },
  { key: "good", label: "Good", cls: "rating-good" },
  { key: "easy", label: "Easy", cls: "rating-easy" },
] as const;

/** The global queue, or (with `group`) the same queue filtered to one group:
 * same cards, same FSRS state, so a review here counts everywhere. */
export default function StudyOverlay({ onClose, group }: { onClose: () => void; group?: { id: number; name: string } | null }) {
  const gid = group?.id ?? null;
  const [data, setData] = useState<StudyNext | null>(null);
  const [flipped, setFlipped] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [deal, setDeal] = useState(0);
  const shownAt = useRef(performance.now());

  const show = (d: StudyNext) => {
    setData(d); setFlipped(false); setDeal((n) => n + 1); shownAt.current = performance.now();
  };

  useEffect(() => { api.studyNext(gid).then(show).catch(() => setErr("Couldn't load the study queue.")); }, [gid]);

  // A learning card due later today: wait for it instead of ending the session.
  useEffect(() => {
    if (!data || data.card || !data.next_learning_in_s) return;
    const t = window.setTimeout(() => api.studyNext(gid).then(show).catch(() => {}),
      Math.min(60, Math.max(5, data.next_learning_in_s)) * 1000);
    return () => window.clearTimeout(t);
  }, [data, gid]);

  const rate = useCallback(async (rating: string) => {
    if (!data?.card || busy) return;
    setBusy(true); setErr(null);
    try {
      show(await api.review(data.card.id, rating, Math.round(performance.now() - shownAt.current), gid));
    } catch { setErr("Couldn't save that answer. Try again."); }
    finally { setBusy(false); }
  }, [data, busy, gid]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (!data?.card) return;
      if ((e.key === " " || e.key === "Enter") && !flipped) { e.preventDefault(); setFlipped(true); }
      if (flipped && ["1", "2", "3", "4"].includes(e.key)) rate(RATINGS[+e.key - 1].key);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [data, flipped, rate, onClose]);

  const c = data?.counts;
  const card = data?.card;
  const capped = !!c && c.new === 0 && c.new_available > 0 && c.new_today >= c.new_limit;

  return (
    <div className="study" role="dialog" aria-modal="true" aria-label={group ? `Study ${group.name}` : "Study"}>
      <div className="study-top">
        <div className="study-top-l">
          {group && <span className="study-scope">{group.name}</span>}
          {c && (
            <span className="study-tally" aria-label={`${c.new} new, ${c.learning} learning, ${c.review} due`}>
              <span className={card?.queue === "new" ? "cur" : ""}><b>{c.new}</b> new</span>
              <span className={card?.queue === "learning" ? "cur" : ""}><b>{c.learning}</b> learning</span>
              <span className={card?.queue === "review" ? "cur" : ""}><b>{c.review}</b> due</span>
            </span>
          )}
        </div>
        <button className="icon-btn" onClick={onClose} aria-label="Close study"><X size={18} /></button>
      </div>

      <div className="study-body">
        {card ? (
          <>
            <div className="deal" key={deal}>
              <button className={`fcard lg ${flipped ? "flipped" : ""}`} onClick={() => setFlipped((f) => !f)}
                aria-label={flipped ? "Show the front" : "Show the answer"}>
                <span className="fcard-inner">
                  <CardFace card={card} side="es" hint={flipped ? undefined : "Tap to flip"} />
                  <CardBack card={card} side="es" />
                </span>
              </button>
            </div>
            <div className={`rating-row ${flipped ? "show" : ""}`}>
              {RATINGS.map((r, i) => (
                <button key={r.key} className={`rating-btn ${r.cls}`} onClick={() => rate(r.key)} disabled={!flipped || busy}
                  aria-keyshortcuts={String(i + 1)}>
                  <span className="rating-ivl">{data?.intervals?.[r.key]}</span>
                  {r.label}
                </button>
              ))}
            </div>
            {!flipped && <button className="ghost-btn show-answer" onClick={() => setFlipped(true)}>Show answer</button>}
          </>
        ) : data ? (
          <div className="study-done">
            <span className="study-done-mark" aria-hidden="true" />
            {data.next_learning_in_s ? (
              <>
                <p className="study-done-title">Short break</p>
                <p className="verb-sub">A learning card comes back in about {Math.ceil(data.next_learning_in_s / 60)} min. Stay here or come back later.</p>
              </>
            ) : (
              <>
                <p className="study-done-title">All done for today</p>
                <p className="verb-sub">
                  {capped
                    ? `Today's ${c!.new_limit} new cards are in. More unlock after 4:00, or raise the limit under Cards.`
                    : group ? "Nothing else is due in this group." : "Nothing else is due. New cards unlock again after 4:00."}
                </p>
              </>
            )}
            <button className="primary-btn" onClick={onClose}>Close</button>
          </div>
        ) : null}
        {err && <p className="speak-error" role="alert">{err}</p>}
      </div>
    </div>
  );
}
