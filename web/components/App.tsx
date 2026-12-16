import { useCallback, useEffect, useRef, useState } from "react";
import { History, Layers, Mic, Plus } from "lucide-react";
import { api, bootstrap, Me, PublicConfig } from "@/lib/api";
import AccountSheet from "./AccountSheet";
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
  const [me, setMe] = useState<Me | null>(null);
  const [cfg, setCfg] = useState<PublicConfig | null>(null);
  const [account, setAccount] = useState(false);
  const [bootErr, setBootErr] = useState(false);
  const ready = me !== null && me.kind !== null;

  // Identity first (guest token or account session), then everything else.
  useEffect(() => {
    const onMe = (e: Event) => { setMe((e as CustomEvent<Me>).detail); bump(); };
    const onImported = (e: Event) => {
      const d = (e as CustomEvent<{ sessions: number; cards: number; reviews: number }>).detail;
      if (d.sessions || d.cards || d.reviews) say("Your guest progress is now in your account");
    };
    window.addEventListener("cachai:me", onMe);
    window.addEventListener("cachai:imported", onImported);
    bootstrap().catch(() => setBootErr(true));
    api.config().then(setCfg).catch(() => {});
    const qs = new URLSearchParams(location.search);
    if (qs.has("signedin")) say("You're signed in");
    if (qs.has("signin_error")) say("Sign-in didn't work. Please try again.");
    if (qs.has("signedin") || qs.has("signin_error")) history.replaceState(null, "", "/");
    return () => { window.removeEventListener("cachai:me", onMe); window.removeEventListener("cachai:imported", onImported); };
  }, [bump, say]);

  // Quota/AI state refresh whenever something may have used AI.
  useEffect(() => {
    if (!ready) return;
    api.me().then((m) => setMe((old) => (old && m.kind === old.kind ? { ...old, quota: m.quota } : old))).catch(() => {});
    api.config().then(setCfg).catch(() => {});
  }, [refresh, ready]);

  // Self-hosted, cookieless Umami, served from our own domain under /u/.
  // Only if configured, and never when the browser asks not to be tracked.
  useEffect(() => {
    const id = cfg?.umami_website_id;
    const nav = navigator as Navigator & { globalPrivacyControl?: boolean };
    if (!id || navigator.doNotTrack === "1" || nav.globalPrivacyControl || document.getElementById("umami")) return;
    const el = document.createElement("script");
    el.id = "umami"; el.defer = true; el.src = "/u/script.js";
    el.setAttribute("data-website-id", id);
    el.setAttribute("data-host-url", "/u");
    el.setAttribute("data-do-not-track", "true");
    el.setAttribute("data-exclude-search", "true");
    el.setAttribute("data-exclude-hash", "true");
    document.head.appendChild(el);
  }, [cfg?.umami_website_id]);

  const aiOff = cfg && !cfg.ai.available ? cfg.ai.message : me?.quota && me.quota.remaining === 0
    ? (me.kind === "user" ? "You've used all AI feedbacks for today. Come back tomorrow."
      : "You've used today's free AI feedbacks. Sign in for more, or come back tomorrow.") : null;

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
        <HistoryPane refreshKey={refresh} onOpen={setDetailId} ready={ready} me={me} onAccount={() => setAccount(true)} />
        <SpeakPane onRecorded={(id) => { setFeedbackId(id); bump(); }} busy={feedbackId !== null} aiOff={aiOff} ready={ready} />
        {ready ? (
          <CardsPane refreshKey={refresh} onStudy={(group) => setStudying({ group: group ?? null })} onOpenSession={setDetailId}
            openRequest={openGroup} />
        ) : <section className="pane" aria-label="Cards" />}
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
        <ListSheet onClose={() => setListSheet(false)} guestMax={cfg?.limits.guest_list_max ?? 20} aiOff={aiOff}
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
      {account && me && <AccountSheet me={me} cfg={cfg} onClose={() => { setAccount(false); bump(); }} say={say} />}
      {bootErr && <p className="boot-error" role="alert">Couldn't reach the server. Reload to try again.</p>}
      <Toast msg={toast} onDone={clearToast} />
    </div>
  );
}
