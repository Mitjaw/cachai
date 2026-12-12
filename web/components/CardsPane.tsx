"use client";
import { useEffect, useState } from "react";
import { Check, ChevronLeft, Minus, Pin, PinOff, Play, Plus, Shuffle, Trash2 } from "lucide-react";
import { api, Card, Counts, Group, GroupDetail } from "@/lib/api";
import { CardFace, CardBack } from "./Flashcard";

export function WaveTrack({ value, max, size = "md" }: { value: number; max: number; size?: "sm" | "md" }) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  const complete = max > 0 && value >= max;
  return (
    <div className={`wave-track wave-track-${size} ${complete ? "complete" : ""}`} role="progressbar"
      aria-valuenow={value} aria-valuemax={max} aria-valuemin={0}>
      <span className="wave-tick" style={{ left: "25%" }} />
      <span className="wave-tick" style={{ left: "50%" }} />
      <span className="wave-tick" style={{ left: "75%" }} />
      <div className="wave-fill" style={{ width: `${pct}%` }} />
      <span className="wave-count">{complete ? <Check size={11} /> : `${value}/${max}`}</span>
    </div>
  );
}

/** Progress ring: the only thing that distinguishes one group from another. */
export function Ring({ value, max, size = 46 }: { value: number; max: number; size?: number }) {
  const r = (size - 6) / 2;
  const c = 2 * Math.PI * r;
  const frac = max > 0 ? Math.min(1, value / max) : 0;
  const done = max > 0 && value >= max;
  return (
    <span className={`ring ${done ? "done" : ""}`} style={{ width: size, height: size }} role="img"
      aria-label={`${value} of ${max} learned`}>
      <svg viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <circle className="ring-track" cx={size / 2} cy={size / 2} r={r} />
        {frac > 0 && <circle className="ring-fill" cx={size / 2} cy={size / 2} r={r}
          strokeDasharray={`${c * frac} ${c}`} />}
      </svg>
      <span className="ring-label">{done ? <Check size={size * 0.36} strokeWidth={3} /> : <>{Math.round(frac * 100)}<small>%</small></>}</span>
    </span>
  );
}

/** "17 new · 1 learning · 0 due", or an all-done state. Used on the Cards
 * pane and on a group's page. */
export function StudyBanner({ counts, onStudy, label = "Study", compact = false }:
  { counts: Counts | null; onStudy: () => void; label?: string; compact?: boolean }) {
  const done = !!counts && counts.total === 0;
  const capped = !!counts && done && counts.new_available > 0 && counts.new_today >= counts.new_limit;
  return (
    <button className={`study-btn ${done ? "is-done" : ""} ${compact ? "compact" : ""}`} onClick={onStudy}
      disabled={!counts || done}>
      <span className="study-main">
        <span className="study-label">{done ? "All done for today" : label}</span>
        {counts && (done ? (
          <span className="study-sub">
            {capped ? `Today's ${counts.new_limit} new cards are in. More after 4:00.` : "Nothing due. Come back tomorrow."}
          </span>
        ) : (
          <span className="study-counts">
            <span><b>{counts.new}</b> new</span><i aria-hidden="true">·</i>
            <span><b>{counts.learning}</b> learning</span><i aria-hidden="true">·</i>
            <span><b>{counts.review}</b> due</span>
          </span>
        ))}
      </span>
      <span className="study-go" aria-hidden="true">{done ? <Check size={22} strokeWidth={3} /> : <Play size={20} fill="currentColor" />}</span>
    </button>
  );
}

type Dir = "es" | "en" | "mixed";

export function FlipGrid({ cards, onChange }: { cards: Card[]; onChange: (c: Card) => void }) {
  const [dir, setDir] = useState<Dir>("es");
  const [flipped, setFlipped] = useState<Record<number, boolean>>({});
  const [mixed, setMixed] = useState<Record<number, "es" | "en">>({});

  useEffect(() => {
    setFlipped({});
    if (dir === "mixed") setMixed(Object.fromEntries(cards.map((c) => [c.id, Math.random() < 0.5 ? "es" : "en"])));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dir]);

  async function toggleKnown(c: Card) {
    try { onChange(await api.known(c.id, !c.learned)); } catch {}
  }

  return (
    <>
      <div className="section-dir-row">
        <span className="setup-label">Show first</span>
        <div className="segmented">
          <button className={dir === "es" ? "active" : ""} onClick={() => setDir("es")}>Español</button>
          <button className={dir === "en" ? "active" : ""} onClick={() => setDir("en")}>English</button>
          <button className={dir === "mixed" ? "active" : ""} onClick={() => setDir("mixed")}><Shuffle size={12} /> Mixed</button>
        </div>
      </div>
      <div className="word-grid">
        {cards.map((w) => {
          const side = dir === "mixed" ? mixed[w.id] ?? "es" : dir;
          const isFlipped = !!flipped[w.id];
          return (
            <div key={`${w.id}-${dir}`} className="word-cell">
              <button className={`fcard sm ${isFlipped ? "flipped" : ""}`} aria-pressed={isFlipped}
                aria-label={isFlipped ? "Show front" : "Flip card"}
                onClick={() => setFlipped((f) => ({ ...f, [w.id]: !f[w.id] }))}>
                <span className="fcard-inner">
                  <CardFace card={w} side={side} size="sm" />
                  <CardBack card={w} side={side} size="sm" />
                </span>
              </button>
              <button className={`mark-chip ${w.learned ? "on" : ""}`} onClick={() => toggleKnown(w)}
                title={w.learned ? "Back to new" : "Mark as known"}>
                {w.learned ? <Pin size={12} fill="currentColor" /> : <PinOff size={12} />}
                {w.learned ? "Learned" : "I know it"}
              </button>
            </div>
          );
        })}
      </div>
    </>
  );
}

function GroupGrid({ groups, onOpen, numbered, label = "Sesión" }: { groups: Group[]; onOpen: (id: number) => void; numbered: boolean; label?: string }) {
  return (
    <div className="section-grid">
      {groups.map((s, i) => {
        const done = s.total > 0 && s.learned === s.total;
        return (
          <button key={s.id} className={`section-card ${done ? "done" : ""}`} onClick={() => onOpen(s.id)}>
            <span className="section-top">
              <span className="section-num">{numbered ? String(i + 1).padStart(2, "0") : label}</span>
              <Ring value={s.learned} max={s.total} />
            </span>
            <span className="section-name">{s.name}</span>
            <span className="section-count">{s.learned} / {s.total} learned</span>
          </button>
        );
      })}
    </div>
  );
}

export default function CardsPane({ refreshKey, onStudy, onOpenSession, openRequest }:
  { refreshKey: number; onStudy: (group?: { id: number; name: string }) => void; onOpenSession: (id: number) => void;
    openRequest?: { id: number; n: number } | null }) {
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [due, setDue] = useState<Counts | null>(null);
  const [open, setOpen] = useState<GroupDetail | null>(null);
  const [groupDue, setGroupDue] = useState<Counts | null>(null);
  const [newPerDay, setNewPerDay] = useState<number | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const load = () => {
    api.groups().then(setGroups).catch(() => {});
    api.stats().then((s) => setDue(s.due)).catch(() => {});
  };
  useEffect(load, [refreshKey]);
  useEffect(() => { api.settings().then((s) => setNewPerDay(s.new_per_day)).catch(() => {}); }, []);

  // Refresh the open group (cards + its own queue counts) after studying.
  useEffect(() => {
    if (!open) return;
    api.group(open.id).then(setOpen).catch(() => {});
    api.studyNext(open.id).then((n) => setGroupDue(n.counts)).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshKey, open?.id]);

  // A list was just created elsewhere: open it.
  useEffect(() => {
    if (openRequest) openGroup(openRequest.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openRequest?.n]);

  async function deleteList() {
    if (!open) return;
    if (!confirmDelete) { setConfirmDelete(true); return; }
    try {
      await api.deleteGroup(open.id);
      setOpen(null); setConfirmDelete(false); load();
      document.querySelector(".pane-cards")?.scrollTo(0, 0);
    } catch {}
  }

  async function openGroup(id: number) {
    setGroupDue(null);
    setConfirmDelete(false);
    try {
      setOpen(await api.group(id));
      document.querySelector(".pane-cards")?.scrollTo(0, 0);
    } catch {}
  }

  async function changeLimit(delta: number) {
    if (newPerDay === null) return;
    const v = Math.max(0, newPerDay + delta);
    setNewPerDay(v);
    try { await api.putSettings(v); load(); } catch {}
  }

  const topics = groups?.filter((g) => g.section === "topics") ?? [];
  const sessions = groups?.filter((g) => g.section === "sessions") ?? [];
  const lists = groups?.filter((g) => g.section === "lists") ?? [];

  if (open) {
    const learned = open.cards.filter((c) => c.learned).length;
    return (
      <section className="pane pane-cards" aria-label="Cards">
        <div className="pane-inner">
          <button className="back-btn" onClick={() => { setOpen(null); load(); document.querySelector(".pane-cards")?.scrollTo(0, 0); }}><ChevronLeft size={16} /> All groups</button>
          <div className="group-head">
            <div>
              <h2 className="group-title">{open.name}</h2>
              <p className="verb-sub">{open.cards.length} {open.cards.length === 1 ? "word" : "words"} · {learned} learned
                {open.session_id && <> · <button className="link-btn" onClick={() => onOpenSession(open.session_id!)}>Open session</button></>}
              </p>
            </div>
            <Ring value={learned} max={open.cards.length} size={58} />
          </div>
          <div className="group-study">
            <StudyBanner counts={groupDue} label="Study this group" compact
              onStudy={() => onStudy({ id: open.id, name: open.name })} />
          </div>
          <FlipGrid cards={open.cards} onChange={(c) => setOpen((o) => o && { ...o, cards: o.cards.map((x) => (x.id === c.id ? c : x)) })} />
          {open.section === "lists" && (
            <div className="danger-zone">
              <button className={`delete-btn ${confirmDelete ? "confirm" : ""}`} onClick={deleteList}
                onBlur={() => setConfirmDelete(false)}>
                <Trash2 size={15} /> {confirmDelete ? "Tap again to delete this list" : "Delete list"}
              </button>
              <p className="legend">Words that are also in another group stay, with their progress. Words only in this list are removed.</p>
            </div>
          )}
        </div>
      </section>
    );
  }

  return (
    <section className="pane pane-cards" aria-label="Cards">
      <div className="pane-inner">
        <StudyBanner counts={due} onStudy={() => onStudy()} />

        <h3 className="group-section">Sessions</h3>
        {sessions.length ? (
          <GroupGrid groups={sessions} onOpen={openGroup} numbered={false} />
        ) : (
          <p className="legend">Words you save after speaking land here, one group per session.</p>
        )}

        <h3 className="group-section">My lists</h3>
        {lists.length ? (
          <GroupGrid groups={lists} onOpen={openGroup} numbered={false} label="Lista" />
        ) : (
          <p className="legend">Tap + to have a list built for anything you want to talk about.</p>
        )}

        <h3 className="group-section">Topics</h3>
        {groups && !topics.length && <p className="legend">No topic groups yet.</p>}
        <GroupGrid groups={topics} onOpen={openGroup} numbered />

        <div className="settings-row">
          <span>New cards per day</span>
          <div className="stepper">
            <button onClick={() => changeLimit(-5)} aria-label="Fewer new cards"><Minus size={14} /></button>
            <b>{newPerDay ?? "–"}</b>
            <button onClick={() => changeLimit(5)} aria-label="More new cards"><Plus size={14} /></button>
          </div>
        </div>
      </div>
    </section>
  );
}
