import { useEffect, useState } from "react";
import { UserRound } from "lucide-react";
import { Activity, api, fmtClock, Me, MODE_LABEL, SessionSummary, Stats } from "@/lib/api";
import LegalLinks from "./LegalLinks";

const STATUS: Record<string, string> = {
  transcribing: "Transcribing", analyzing: "Analyzing", ready: "Not saved yet", error: "Needs attention", saved: "",
};
const WEEKS = 12;
const DOW = ["L", "", "M", "", "V", "", "D"];
const TZ = "America/Santiago";
const ROLLOVER_H = 4; // study days run 04:00 to 04:00 local, as on the server

function dayLabel(iso: string) {
  const d = new Date(iso);
  return d.toLocaleDateString("es-CL", { weekday: "short", day: "numeric", month: "short" });
}

// Dates as plain YYYY-MM-DD study days, computed in UTC so no timezone shifts.
const parse = (iso: string) => { const [y, m, d] = iso.split("-").map(Number); return new Date(Date.UTC(y, m - 1, d)); };
const fmt = (d: Date) => d.toISOString().slice(0, 10);
/** The study day a session belongs to (same buckets as /api/stats). */
const studyDay = (iso: string) => new Date(Date.parse(iso) - ROLLOVER_H * 3600e3).toLocaleDateString("en-CA", { timeZone: TZ });
const longDay = (d: string) => parse(d).toLocaleDateString("es-CL", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });

/** 0 = nothing; 1–4 = four greens. A recorded session counts like ten reviews. */
function level(a?: Activity) {
  const v = (a?.reviews ?? 0) + (a?.sessions ?? 0) * 10;
  if (v <= 0) return 0;
  if (v < 10) return 1;
  if (v < 25) return 2;
  if (v < 50) return 3;
  return 4;
}

type Cell = { d: string; a?: Activity; future: boolean };

/** Last 12 weeks, Monday-first columns, today outlined. Tap a day to see
 * what you did. */
function Heatmap({ today, activity, streak, sessions, onOpen }:
  { today: string; activity: Activity[]; streak: number; sessions: SessionSummary[]; onOpen: (id: number) => void }) {
  const [sel, setSel] = useState<string | null>(null);
  const byDay = new Map(activity.map((a) => [a.d, a]));
  const end = parse(today);
  const dow = (end.getUTCDay() + 6) % 7; // Mon=0
  const start = new Date(end.getTime() - ((WEEKS - 1) * 7 + dow) * 86400000);
  const cols: Cell[][] = [];
  for (let w = 0; w < WEEKS; w++) {
    const col = [];
    for (let i = 0; i < 7; i++) {
      const day = new Date(start.getTime() + (w * 7 + i) * 86400000);
      const d = fmt(day);
      col.push({ d, a: byDay.get(d), future: day > end });
    }
    cols.push(col);
  }
  // A month label over the first column that starts in it; skipped if it
  // would run into the previous label.
  const months = new Map<number, string>();
  let lastW = -9;
  cols.forEach((col, w) => {
    const first = parse(col[0].d);
    const prev = w > 0 ? parse(cols[w - 1][0].d) : null;
    if ((!prev || prev.getUTCMonth() !== first.getUTCMonth()) && w - lastW >= 3) {
      months.set(w, first.toLocaleDateString("es-CL", { month: "short", timeZone: "UTC" }).replace(".", ""));
      lastW = w;
    }
  });
  const selA = sel ? byDay.get(sel) : undefined;
  const selSessions = sel ? sessions.filter((s) => studyDay(s.started_at) === sel) : [];

  return (
    <div className="heat">
      <div className="heat-head">
        <span className="heat-title">Last {WEEKS} weeks</span>
        <span className={`heat-streak ${streak > 0 ? "on" : ""}`}>
          <b>{streak}</b> {streak === 1 ? "day" : "days"} in a row
        </span>
      </div>
      <div className="heat-grid" style={{ gridTemplateColumns: `14px repeat(${WEEKS}, 1fr)` }}>
        <span />
        {cols.map((_, w) => <span key={`m${w}`} className="heat-month">{months.get(w) ?? ""}</span>)}
        {DOW.map((label, i) => (
          <Row key={i} label={label} cells={cols.map((c) => c[i])} today={today} sel={sel}
            onPick={(d) => setSel((cur) => (cur === d ? null : d))} />
        ))}
      </div>
      <div className="heat-legend" aria-hidden="true">
        <span>less</span>{[0, 1, 2, 3, 4].map((l) => <i key={l} className={`hl-${l}`} />)}<span>more</span>
      </div>
      {sel ? (
        <div className="heat-day">
          <div className="heat-day-head">
            <span className="heat-day-date">{longDay(sel)}</span>
            <span className="heat-day-sum">{selA?.reviews ?? 0} {selA?.reviews === 1 ? "review" : "reviews"}</span>
          </div>
          {selSessions.length ? (
            <ul className="heat-day-list">
              {selSessions.map((s) => (
                <li key={s.id}>
                  <button onClick={() => onOpen(s.id)}>
                    <span>{s.title ?? "Sesión"}</span>
                    <em>{s.duration_s ? fmtClock(s.duration_s) : ""}{s.word_count ? ` · ${s.word_count} words` : ""}</em>
                  </button>
                </li>
              ))}
            </ul>
          ) : <p className="heat-day-none">No speaking sessions this day.</p>}
        </div>
      ) : <p className="heat-hint">Tap a day to see its sessions.</p>}
    </div>
  );
}

function Row({ label, cells, today, sel, onPick }:
  { label: string; cells: Cell[]; today: string; sel: string | null; onPick: (d: string) => void }) {
  return (
    <>
      <span className="heat-dow">{label}</span>
      {cells.map((c) => c.future ? <span key={c.d} className="heat-cell future" /> : (
        <button key={c.d} type="button" onClick={() => onPick(c.d)}
          className={`heat-cell hl-${level(c.a)} ${c.d === today ? "today" : ""} ${c.d === sel ? "sel" : ""}`}
          aria-pressed={c.d === sel}
          aria-label={`${longDay(c.d)}: ${c.a?.reviews ?? 0} reviews, ${c.a?.sessions ?? 0} sessions`} />
      ))}
    </>
  );
}

export default function HistoryPane({ refreshKey, onOpen, ready, me, onAccount }: {
  refreshKey: number; onOpen: (id: number) => void; ready: boolean; me: Me | null; onAccount: () => void;
}) {
  const [stats, setStats] = useState<Stats | null>(null);
  const [list, setList] = useState<SessionSummary[] | null>(null);
  useEffect(() => {
    if (!ready) return;
    api.stats().then(setStats).catch(() => {});
    api.sessions().then(setList).catch(() => {});
  }, [refreshKey, ready]);

  return (
    <section className="pane pane-history" aria-label="History">
      <div className="pane-inner">
        <div className="history-top">
          <button className="acct-btn" onClick={onAccount}>
            <UserRound size={16} /> {me?.kind === "user" ? (me.email ?? "Account") : "Guest · Sign in"}
          </button>
        </div>
        <div className="stat-panel">
          <div className="stat-strip">
            <div className="stat">
              <b>{stats ? stats.activity.reduce((n, a) => n + a.reviews, 0) : "–"}</b>
              <span>reviews, {WEEKS} wk</span>
            </div>
            <div className="stat">
              <b>{stats?.learned ?? "–"}</b>
              <span>cards learned</span>
            </div>
            <div className="stat">
              <b>{stats?.sessions ?? "–"}</b>
              <span>{stats?.sessions === 1 ? "session" : "sessions"}</span>
            </div>
          </div>
          {stats && <Heatmap today={stats.today} activity={stats.activity} streak={stats.streak}
            sessions={list ?? []} onOpen={onOpen} />}
        </div>

        <h3 className="group-section">Sessions</h3>
        {list && list.length === 0 && (
          <p className="legend">No sessions yet. Swipe to the middle, draw a topic and talk for a minute.</p>
        )}
        <ul className="session-list">
          {list?.map((s) => (
            <li key={s.id}>
              <button className="session-row" onClick={() => onOpen(s.id)}>
                <span className="session-date">{dayLabel(s.started_at)}</span>
                <span className="session-main">
                  <span className="session-title">{s.title ?? "Sesión"}</span>
                  <span className="session-meta">
                    {MODE_LABEL[s.mode]}
                    {s.duration_s ? ` · ${fmtClock(s.duration_s)}` : ""}
                    {s.word_count ? ` · ${s.word_count} words` : ""}
                    {STATUS[s.status] ? <em> · {STATUS[s.status]}</em> : null}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
        <LegalLinks />
      </div>
    </section>
  );
}
