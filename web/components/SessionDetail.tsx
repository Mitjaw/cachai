import { useEffect, useState } from "react";
import { getRecording } from "@/lib/localAudio";
import { ChevronLeft } from "lucide-react";
import { api, Card, fmtClock, MODE_LABEL, Session } from "@/lib/api";
import { WordItem } from "./FeedbackSheet";
import { FlipGrid } from "./CardsPane";

export default function SessionDetail({ id, onClose, onReview }: { id: number; onClose: () => void; onReview: (id: number) => void }) {
  const [s, setS] = useState<Session | null>(null);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  useEffect(() => { api.session(id).then(setS).catch(() => {}); }, [id]);
  // Playback only from this device: the server never keeps audio.
  useEffect(() => {
    let url: string | null = null;
    getRecording(id).then((b) => { if (b && b.size) { url = URL.createObjectURL(b); setAudioUrl(url); } });
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [id]);
  const when = s ? new Date(s.started_at).toLocaleString("es-CL", { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" }) : "";

  return (
    <div className="detail" role="dialog" aria-modal="true" aria-label="Session">
      <div className="pane-inner">
        <button className="back-btn" onClick={onClose}><ChevronLeft size={16} /> Back</button>
        {s && (
          <>
            <p className="verb-sub cap">{when}</p>
            <h2 className="detail-prompt">{s.topic.prompt ?? "Sesión"}</h2>
            <p className="verb-sub">{MODE_LABEL[s.mode]}{s.duration_s ? ` · ${fmtClock(s.duration_s)}` : ""}</p>

            {audioUrl && <audio className="audio" controls preload="metadata" src={audioUrl} />}

            <h3 className="group-section">What you said</h3>
            <p className="transcript-text">{s.transcript || s.live_transcript || "No transcript."}</p>

            <h3 className="group-section">Words</h3>
            {s.cards && s.cards.length > 0 ? (
              <FlipGrid cards={s.cards} onChange={(c: Card) => setS((x) => x && { ...x, cards: x.cards!.map((y) => (y.id === c.id ? c : y)) })} />
            ) : s.feedback?.items.length ? (
              <>
                <div className="fb-list">{s.feedback.items.map((it, i) => <WordItem key={i} item={it} />)}</div>
                {s.status === "ready" && <button className="primary-btn wide" onClick={() => onReview(s.id)}>Choose words to add</button>}
              </>
            ) : (
              <p className="legend">{s.error ?? "No words for this session."}</p>
            )}
            {s.status === "error" && s.can_retry && <button className="primary-btn wide" onClick={() => onReview(s.id)}>Retry</button>}
          </>
        )}
      </div>
    </div>
  );
}
