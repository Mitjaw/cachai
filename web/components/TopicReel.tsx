"use client";
/**
 * The topic deck. It starts face-down; "Draw" spins a strip of cards past a
 * marker, crate-style (fast start, long deceleration, a small overshoot that
 * settles on the winner), then the drawn card flips open. A tap during the
 * spin skips to the result. Drawing again repeats the spin.
 */
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Shuffle } from "lucide-react";
import { api, Topic, TYPE_LABEL } from "@/lib/api";
import Logo from "./Logo";
import Wordmark from "./Wordmark";

const ITEM_W = 118;
const GAP = 10;
const STRIP_LEN = 34;
const WIN_INDEX = 28;
const SPIN_MS = 1900;
const SETTLE_MS = 260;
const SKIP_MS = 240;
const FLIP_MS = 540;

type Phase = "hidden" | "spin" | "settle" | "flip" | "card";

function shuffle<T>(a: T[]): T[] {
  const b = [...a];
  for (let i = b.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [b[i], b[j]] = [b[j], b[i]];
  }
  return b;
}

const COOLDOWN_MS = 7 * 24 * 3600 * 1000;

/** Offline fallback for the server's draw: same rule (nothing used in the
 * last 7 days; if all were, the least recently used). */
function localPick(topics: Topic[], currentId: number | null): Topic {
  const pool = topics.filter((t) => t.id !== currentId);
  const cutoff = Date.now() - COOLDOWN_MS;
  const fresh = pool.filter((t) => !t.last_used || Date.parse(t.last_used) < cutoff);
  if (fresh.length) return fresh[Math.floor(Math.random() * fresh.length)];
  return pool.reduce((a, b) => (Date.parse(a.last_used!) <= Date.parse(b.last_used!) ? a : b));
}

type Props = { topics: Topic[]; current: Topic | null; onDrawn: (t: Topic) => void; disabled: boolean };

export default function TopicReel({ topics, current, onDrawn, disabled }: Props) {
  const [phase, setPhase] = useState<Phase>(current ? "card" : "hidden");
  const [strip, setStrip] = useState<Topic[] | null>(null);
  const [offset, setOffset] = useState(0);
  const [skipping, setSkipping] = useState(false);
  const winner = useRef<Topic | null>(null);
  const jitter = useRef(0);
  const viewport = useRef<HTMLDivElement>(null);
  const stripEl = useRef<HTMLDivElement>(null);

  const centerOffset = (extra = 0) => {
    const w = viewport.current?.clientWidth ?? 340;
    return -(WIN_INDEX * (ITEM_W + GAP) + ITEM_W / 2 - w / 2) + extra;
  };

  const spinning = phase === "spin" || phase === "settle";

  const fetching = useRef(false);

  async function draw() {
    if (disabled || spinning || phase === "flip" || topics.length < 2 || fetching.current) return;
    fetching.current = true;
    let win: Topic;
    try { win = await api.drawTopic(current?.id ?? null); }
    catch { win = localPick(topics, current?.id ?? null); }
    finally { fetching.current = false; }
    winner.current = win;
    const items: Topic[] = [];
    while (items.length < STRIP_LEN) items.push(...shuffle(topics));
    items.length = STRIP_LEN;
    items[WIN_INDEX] = win;
    // Land a little off-centre, then settle: a near-miss reads better than a dead stop.
    jitter.current = (Math.random() - 0.5) * ITEM_W * 0.7;
    setSkipping(false);
    setStrip(items);
    setOffset(0);
    setPhase("spin");
  }

  function skip() {
    if (phase !== "spin" || skipping) return;
    // Retargeting a running transition starts from the current position.
    setSkipping(true);
    setPhase("settle");
    setOffset(centerOffset(0));
  }

  // Start the transition one frame after the strip has rendered at 0.
  useLayoutEffect(() => {
    if (phase !== "spin") return;
    const id = requestAnimationFrame(() => requestAnimationFrame(() => setOffset(centerOffset(jitter.current))));
    return () => cancelAnimationFrame(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase]);

  // Haptic tick each time a card edge crosses the marker (Android only).
  useEffect(() => {
    if (!spinning || !("vibrate" in navigator)) return;
    let last = 0, raf = 0;
    const loop = () => {
      const el = stripEl.current;
      if (el) {
        const m = new DOMMatrixReadOnly(getComputedStyle(el).transform);
        const idx = Math.floor(-m.m41 / (ITEM_W + GAP));
        if (idx !== last) { last = idx; try { navigator.vibrate(3); } catch {} }
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [spinning]);

  function onTransitionEnd(e: React.TransitionEvent) {
    if (e.target !== stripEl.current) return;
    if (phase === "spin") {
      setPhase("settle");
      setOffset(centerOffset(0));
    } else if (phase === "settle") {
      onDrawn(winner.current!);
      setPhase("flip");
      window.setTimeout(() => { setPhase("card"); setStrip(null); }, FLIP_MS);
    }
  }

  const transition = phase === "spin" ? `transform ${SPIN_MS}ms cubic-bezier(.12,.8,.18,1)`
    : phase === "settle" ? (skipping ? `transform ${SKIP_MS}ms cubic-bezier(.2,.9,.3,1)` : `transform ${SETTLE_MS}ms cubic-bezier(.3,1.5,.5,1)`)
    : "none";

  const shown = phase === "flip" || phase === "card" ? current : null;

  return (
    <div className="topic-area">
      <div className="topic-stage">
        {spinning && strip ? (
          <div className="reel" ref={viewport} onClick={skip} role="button" tabIndex={0}
            aria-label="Drawing a topic. Tap to skip." onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") skip(); }}>
            <div className="reel-marker" aria-hidden="true" />
            <div ref={stripEl} className="reel-strip"
              style={{ transform: `translate3d(${offset}px,0,0)`, transition, gap: GAP }}
              onTransitionEnd={onTransitionEnd}>
              {strip.map((t, i) => (
                <div key={i} className={`reel-item type-${t.type} ${i === WIN_INDEX && phase === "settle" ? "won" : ""}`}
                  style={{ width: ITEM_W }} aria-hidden="true">
                  <span className="reel-type">{TYPE_LABEL[t.type]}</span>
                  <span className="reel-title">{t.title}</span>
                  {t.title_en && <span className="reel-en">{t.title_en}</span>}
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="deck">
            <span className="deck-under deck-under-2" aria-hidden="true" />
            <span className="deck-under" aria-hidden="true" />
            <button className={`tcard ${shown ? "face-up" : ""} ${phase === "flip" ? "flipping" : ""} type-${shown?.type ?? "cotidiano"}`}
              onClick={draw} disabled={disabled || topics.length < 2}
              aria-label={shown ? `${shown.prompt}. Tap to draw another topic.` : "Draw a topic"}>
              <span className="tcard-inner">
                <span className="tcard-face tcard-back" aria-hidden={!!shown}>
                  <Logo size={74} />
                  <Wordmark className="tcard-brand" />
                </span>
                <span className="tcard-face tcard-front" aria-hidden={!shown}>
                  {shown && (
                    <>
                      <span className="tcard-tab">{TYPE_LABEL[shown.type]}</span>
                      <span className="tcard-prompt" lang="es">{shown.prompt}</span>
                      {shown.prompt_en && <span className="tcard-en" lang="en">{shown.prompt_en}</span>}
                    </>
                  )}
                </span>
              </span>
            </button>
          </div>
        )}
      </div>
      <div className="draw-row">
        {phase === "hidden" ? (
          <button className="draw-btn" onClick={draw} disabled={disabled || topics.length < 2}>
            <Shuffle size={17} strokeWidth={2.4} /> Draw a topic
          </button>
        ) : spinning ? (
          <span className="draw-hint">Tap to skip</span>
        ) : (
          <button className="draw-again" onClick={draw} disabled={disabled || phase === "flip"}>
            <Shuffle size={14} strokeWidth={2.4} /> Draw again
          </button>
        )}
      </div>
    </div>
  );
}
