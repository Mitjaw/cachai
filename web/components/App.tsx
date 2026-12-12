"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { History, Layers, Mic, Plus } from "lucide-react";
import SpeakPane from "./SpeakPane";
import HistoryPane from "./HistoryPane";
import CardsPane from "./CardsPane";
import FeedbackSheet from "./FeedbackSheet";
import StudyOverlay from "./StudyOverlay";
import SessionDetail from "./SessionDetail";
import ListSheet from "./ListSheet";
import Toast from "./Toast";

const TABS = [
  { icon: History, label: "History" },
  { icon: Mic, label: "Speak" },
  { icon: Layers, label: "Cards" },
];

export default function App() {
  const pager = useRef<HTMLDivElement>(null);
  const [page, setPage] = useState(1);
  const [feedbackId, setFeedbackId] = useState<number | null>(null);
  const [studying, setStudying] = useState<{ group: { id: number; name: string } | null } | null>(null);
  const [detailId, setDetailId] = useState<number | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [listSheet, setListSheet] = useState(false);
  const [openGroup, setOpenGroup] = useState<{ id: number; n: number } | null>(null);
  const [toast, setToast] = useState<{ text: string; n: number } | null>(null);
  const say = useCallback((text: string) => setToast((t) => ({ text, n: (t?.n ?? 0) + 1 })), []);
  const clearToast = useCallback(() => setToast(null), []);
  const bump = useCallback(() => setRefresh((r) => r + 1), []);

  const goto = useCallback((i: number, smooth = true) => {
    const el = pager.current;
    if (!el) return;
    el.scrollTo({ left: i * el.clientWidth, behavior: smooth ? "smooth" : "auto" });
  }, []);

  useEffect(() => {
    const el = pager.current;
    if (!el) return;
    goto(1, false);
    let raf = 0;
    const onScroll = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => setPage(Math.round(el.scrollLeft / el.clientWidth)));
    };
    const onResize = () => goto(Math.round(el.scrollLeft / el.clientWidth), false);
    el.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onResize);
    return () => { el.removeEventListener("scroll", onScroll); window.removeEventListener("resize", onResize); };
  }, [goto]);

  useEffect(() => { bump(); }, [page, bump]);

  return (
    <div className="app">
      <div className="pager" ref={pager}>
        <HistoryPane refreshKey={refresh} onOpen={setDetailId} />
        <SpeakPane onRecorded={(id) => { setFeedbackId(id); bump(); }} busy={feedbackId !== null} />
        <CardsPane refreshKey={refresh} onStudy={(group) => setStudying({ group: group ?? null })} onOpenSession={setDetailId}
          openRequest={openGroup} />
      </div>

      <nav className="bottom-bar" aria-label="Pages">
        {TABS.map((t, i) => (
          <button key={t.label} className={`bar-btn ${page === i ? "on" : ""} ${i === 1 ? "bar-mic" : ""}`}
            onClick={() => goto(i)} aria-label={t.label} aria-current={page === i ? "page" : undefined}>
            <t.icon size={i === 1 ? 22 : 21} />
          </button>
        ))}
      </nav>

      {/* New AI list: only on the Cards page, floating above the bar */}
      <button className={`fab ${page === 2 && !studying && detailId === null ? "on" : ""}`} onClick={() => setListSheet(true)}
        aria-label="New vocabulary list" tabIndex={page === 2 ? 0 : -1}>
        <Plus size={28} strokeWidth={2.6} />
      </button>
      {listSheet && (
        <ListSheet onClose={() => setListSheet(false)}
          onCreated={(gid, msg) => { setListSheet(false); say(msg); setOpenGroup((o) => ({ id: gid, n: (o?.n ?? 0) + 1 })); bump(); }} />
      )}

      {detailId !== null && (
        <SessionDetail id={detailId} onClose={() => { setDetailId(null); bump(); }}
          onReview={(id) => { setDetailId(null); goto(1); setFeedbackId(id); }} />
      )}
      {feedbackId !== null && (
        <FeedbackSheet sessionId={feedbackId} onClose={() => { setFeedbackId(null); bump(); }} onSaved={(msg) => { bump(); say(msg); }} />
      )}
      {studying && <StudyOverlay group={studying.group} onClose={() => { setStudying(null); bump(); }} />}
      <Toast msg={toast} onDone={clearToast} />
    </div>
  );
}
