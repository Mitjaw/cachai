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
  has_audio: boolean; cards?: Card[];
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

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, { cache: "no-store", ...init });
  if (!r.ok) {
    let msg = `${r.status}`;
    try { msg = (await r.json()).detail ?? msg; } catch {}
    throw new Error(msg);
  }
  return r.json();
}
const json = (method: string, body: unknown): RequestInit => ({
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

export const api = {
  topics: () => req<Topic[]>("/api/topics"),
  drawTopic: (current: number | null) => req<Topic>(`/api/topics/draw${current ? `?current=${current}` : ""}`),
  createSession: (topic_card_id: number | null, mode: Mode, mime: string, audio_info: Record<string, unknown>) =>
    req<{ id: number }>("/api/sessions", json("POST", { topic_card_id, mode, mime, audio_info })),
  chunk: (id: number, seq: number, blob: Blob) =>
    req<{ ok: boolean }>(`/api/sessions/${id}/chunk?seq=${seq}`, { method: "POST", body: blob }),
  finish: (id: number, duration_s: number, live_transcript: string) =>
    req(`/api/sessions/${id}/finish`, json("POST", { duration_s, live_transcript })),
  session: (id: number) => req<Session>(`/api/sessions/${id}`),
  retry: (id: number) => req(`/api/sessions/${id}/retry`, { method: "POST" }),
  save: (id: number, selected: number[]) =>
    req<{ group_id: number; created: number; linked: number }>(`/api/sessions/${id}/save`, json("POST", { selected })),
  sessions: () => req<SessionSummary[]>("/api/sessions"),
  stats: () => req<Stats>("/api/stats"),
  groups: () => req<Group[]>("/api/groups"),
  group: (id: number) => req<GroupDetail>(`/api/groups/${id}`),
  deleteGroup: (id: number) => req<{ ok: boolean; cards_removed: number; cards_kept: number }>(`/api/groups/${id}`, { method: "DELETE" }),
  generateList: (topic: string, mode: Mode, size: number) =>
    req<GeneratedList>("/api/lists/generate", json("POST", { topic, mode, size })),
  createList: (name: string, items: FeedbackItem[]) =>
    req<{ group_id: number; created: number; linked: number }>("/api/lists", json("POST", { name, items })),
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
