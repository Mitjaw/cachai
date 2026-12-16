export type Mode = "chileno" | "neutral" | "profesional";

export type Topic = { id: number; prompt: string; title: string; type: "chile" | "cotidiano" | "opinion" | "cuenta"; title_en?: string | null; prompt_en?: string | null; last_used: string | null };

export type Card = {
  id: number; es: string; en: string; de?: string | null; word_type: string | null;
  example_es: string | null; example_en: string | null; example_de?: string | null; is_chilenismo: boolean;
  state: number; learned: boolean; due: string | null; queue?: "new" | "learning" | "review";
};

export type FeedbackItem = {
  es: string; en: string; de?: string; example_es: string; example_en: string; example_de?: string; word_type: string;
  is_chilenismo: boolean; existing_card_id?: number | null; existing_learned?: boolean;
};

export type Session = {
  id: number; status: "recording" | "transcribing" | "analyzing" | "ready" | "error" | "saved";
  mode: Mode; topic: { id: number | null; prompt: string | null; title: string | null; type: string | null };
  started_at: string; ended_at: string | null; duration_s: number | null;
  transcript: string | null; live_transcript: string | null;
  feedback: { items: FeedbackItem[] } | null; error: string | null; group_id: number | null;
  can_retry: boolean; cards?: Card[];
};

export type SessionSummary = {
  id: number; status: Session["status"]; mode: Mode; title: string | null; prompt: string | null;
  type: string | null; started_at: string; duration_s: number | null; word_count: number; group_id: number | null;
};

export type Group = { id: number; name: string; section: "topics" | "sessions" | "lists"; order_index: number; total: number; learned: number };
export type GroupDetail = { id: number; name: string; section: string; session_id: number | null; cards: Card[] };

export type GeneratedList = { name: string; items: FeedbackItem[] };

export type Counts = { new: number; learning: number; review: number; total: number; new_limit: number; new_today: number; new_available: number };
export type StudyNext = {
  card: Card | null; counts: Counts;
  intervals?: Record<"again" | "hard" | "good" | "easy", string>;
  next_learning_in_s?: number | null;
};

export type Activity = { d: string; reviews: number; sessions: number };
export type Stats = { streak: number; practiced_today: boolean; learned: number; total_cards: number; sessions: number; due: Counts; today: string; activity: Activity[] };

export type Quota = { used: number; limit: number; remaining: number; ai_available: boolean; ai_reason: string | null };
export type Me = { kind: "user" | "guest" | null; email?: string | null; csrf?: string | null; quota?: Quota };
export type PublicConfig = {
  ai: { available: boolean; reason: string | null; message: string | null };
  auth: { magic: boolean; github: boolean };
  limits: { guest_daily: number; user_daily: number; max_audio_s: number; guest_list_max: number; guest_retention_days: number };
  umami_website_id: string | null;
};
export type PowSolution = { algorithm: string; challenge: string; salt: string; number: number; signature: string };

/** Error with the HTTP status and, for quota/AI-off answers, a machine code. */
export class ApiError extends Error {
  constructor(message: string, public status: number, public code?: string) { super(message); }
}

// ── identity ────────────────────────────────────────────────────────────
// Guests: a signed token in localStorage, sent as X-Guest-Token (strictly
// necessary to keep their progress; no cookie). Accounts: an HttpOnly
// session cookie plus a CSRF token held in memory only.
export const GUEST_KEY = "cachai-guest";
let csrf: string | null = null;
let kind: Me["kind"] = null;

const guestToken = () => { try { return localStorage.getItem(GUEST_KEY); } catch { return null; } };
export const isGuest = () => kind === "guest";

function headers(method: string, extra?: HeadersInit): Headers {
  const h = new Headers(extra);
  const g = guestToken();
  if (g && kind !== "user") h.set("X-Guest-Token", g);
  if (csrf && method !== "GET") h.set("X-CSRF-Token", csrf);
  return h;
}

async function parse<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = r.status === 429 ? "Too many requests. Please wait a moment." : `Request failed (${r.status})`;
    let code: string | undefined;
    try {
      const d = (await r.json()).detail;
      if (typeof d === "string") msg = d;
      else if (d && typeof d === "object") { msg = d.message ?? msg; code = d.code; }
    } catch {}
    throw new ApiError(msg, r.status, code);
  }
  return r.json();
}

async function req<T>(path: string, init: RequestInit = {}, retried = false): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const r = await fetch(path, { cache: "no-store", credentials: "same-origin", ...init, headers: headers(method, init.headers) });
  // Session expired or guest pruned: re-establish identity once and retry.
  if (r.status === 401 && !retried) { await bootstrap(true); return req<T>(path, init, true); }
  if (r.status === 403 && csrf && !retried) {
    const body = await r.clone().json().catch(() => null);
    if (typeof body?.detail === "string" && body.detail.includes("CSRF")) { await bootstrap(true); return req<T>(path, init, true); }
  }
  return parse<T>(r);
}

let booting: Promise<Me> | null = null;
/** Find out who we are; become a guest if nobody; import guest progress
 * into the account right after sign-in. */
export function bootstrap(force = false): Promise<Me> {
  if (booting && !force) return booting;
  booting = (async () => {
    const get = async () => parse<Me>(await fetch("/api/me", { cache: "no-store", headers: headers("GET") }));
    let me = await get();
    if (me.kind === "user" && guestToken()) {
      csrf = me.csrf ?? null; kind = "user";
      try {
        const r = await fetch("/api/account/import-guest", {
          method: "POST", cache: "no-store",
          headers: { "X-Guest-Token": guestToken()!, "X-CSRF-Token": csrf ?? "" },
        });
        if (r.ok || r.status === 404) localStorage.removeItem(GUEST_KEY);
        if (r.ok) window.dispatchEvent(new CustomEvent("cachai:imported", { detail: await r.json() }));
      } catch {}
      me = await get();
    }
    if (me.kind === null) {
      if (guestToken()) localStorage.removeItem(GUEST_KEY); // pruned or invalid
      const r = await parse<{ guest_token: string }>(await fetch("/api/guest", { method: "POST", cache: "no-store" }));
      localStorage.setItem(GUEST_KEY, r.guest_token);
      me = await get();
    }
    kind = me.kind; csrf = me.csrf ?? null;
    window.dispatchEvent(new CustomEvent("cachai:me", { detail: me }));
    return me;
  })();
  booting.catch(() => { booting = null; });
  return booting;
}

const json = (method: string, body: unknown): RequestInit => ({
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

export const api = {
  config: () => fetch("/api/config", { cache: "no-store" }).then((r) => parse<PublicConfig>(r)),
  me: () => req<Me>("/api/me"),
  powChallenge: () => req<{ algorithm: string; challenge: string; salt: string; maxnumber: number; signature: string }>("/api/pow/challenge"),
  magicLink: (email: string) => req<{ ok: boolean; message: string }>("/api/auth/magic", json("POST", { email })),
  verifyMagic: (token: string) => req<{ ok: boolean }>("/api/auth/verify", json("POST", { token })),
  logout: () => req("/api/auth/logout", { method: "POST" }),
  logoutAll: () => req<{ ended: number }>("/api/auth/logout-all", { method: "POST" }),
  deleteAccount: () => req("/api/account/delete", json("POST", { confirm: "DELETE" })),
  exportUrl: "/api/account/export",
  exportData: async () => {
    const r = await fetch("/api/account/export", { cache: "no-store", headers: headers("GET") });
    if (!r.ok) throw new ApiError("Export failed", r.status);
    return r.blob();
  },

  topics: () => req<Topic[]>("/api/topics"),
  drawTopic: (current: number | null) => req<Topic>(`/api/topics/draw${current ? `?current=${current}` : ""}`),
  createSession: (topic_card_id: number | null, mode: Mode, mime: string, pow: PowSolution | null) =>
    req<{ id: number }>("/api/sessions", json("POST", { topic_card_id, mode, mime, pow })),
  chunk: (id: number, seq: number, blob: Blob) =>
    req<{ ok: boolean }>(`/api/sessions/${id}/chunk?seq=${seq}`, { method: "POST", body: blob }),
  finish: (id: number, duration_s: number, live_transcript: string) =>
    req(`/api/sessions/${id}/finish`, json("POST", { duration_s, live_transcript })),
  session: (id: number) => req<Session>(`/api/sessions/${id}`),
  retry: (id: number) => req(`/api/sessions/${id}/retry`, { method: "POST" }),
  deleteSession: (id: number) => req(`/api/sessions/${id}`, { method: "DELETE" }),
  save: (id: number, selected: number[]) =>
    req<{ group_id: number; created: number; linked: number }>(`/api/sessions/${id}/save`, json("POST", { selected })),
  sessions: () => req<SessionSummary[]>("/api/sessions"),
  stats: () => req<Stats>("/api/stats"),
  groups: () => req<Group[]>("/api/groups"),
  group: (id: number) => req<GroupDetail>(`/api/groups/${id}`),
  deleteGroup: (id: number) => req<{ ok: boolean; cards_removed: number; cards_kept: number }>(`/api/groups/${id}`, { method: "DELETE" }),
  generateList: (topic: string, mode: Mode, size: number, pow: PowSolution | null) =>
    req<GeneratedList>("/api/lists/generate", json("POST", { topic, mode, size, pow })),
  createList: (name: string, items: FeedbackItem[]) =>
    req<{ group_id: number; created: number; linked: number }>("/api/lists", json("POST", {
      name, items: items.map(({ es, en, de, word_type, example_es, example_en, example_de, is_chilenismo }) =>
        ({ es, en, de, word_type, example_es, example_en, example_de, is_chilenismo })),
    })),
  known: (id: number, known: boolean) => req<Card>(`/api/cards/${id}/known`, json("POST", { known })),
  studyNext: (group_id?: number | null) => req<StudyNext>(`/api/study/next${group_id ? `?group_id=${group_id}` : ""}`),
  review: (card_id: number, rating: string, duration_ms: number, group_id?: number | null) =>
    req<StudyNext>("/api/study/review", json("POST", { card_id, rating, duration_ms, group_id: group_id ?? null })),
  settings: () => req<{ new_per_day: number }>("/api/settings"),
  putSettings: (new_per_day: number) => req<{ new_per_day: number }>("/api/settings", json("PUT", { new_per_day })),
};

export const TYPE_LABEL: Record<string, string> = {
  chile: "Vida en Chile", cotidiano: "Día a día", opinion: "Opinión", cuenta: "Cuenta",
};
export const MODE_LABEL: Record<Mode, string> = { chileno: "Chileno", neutral: "Neutral", profesional: "Profesional" };

/** "10 words added to your deck" (+ how many were already there). */
export function addedMsg(created: number, linked: number) {
  const w = (n: number) => `${n} ${n === 1 ? "word" : "words"}`;
  if (created === 0) return linked ? `${w(linked)} already in your deck, linked` : "Nothing added";
  return `${w(created)} added to your deck` + (linked ? ` · ${linked} already there` : "");
}

export function fmtClock(s: number) {
  const m = Math.floor(s / 60);
  const ss = Math.floor(s % 60);
  return `${m}:${String(ss).padStart(2, "0")}`;
}
