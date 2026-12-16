import { useEffect, useState } from "react";
import { Download, LogOut, Mail, Trash2, X } from "lucide-react";
import { api, ApiError, bootstrap, GUEST_KEY, Me, PublicConfig } from "@/lib/api";
import { clearRecordings } from "@/lib/localAudio";
import { liveTextEnabled, setLiveText } from "@/lib/prefs";
import LegalLinks from "./LegalLinks";

export default function AccountSheet({ me, cfg, onClose, say }: {
  me: Me; cfg: PublicConfig | null; onClose: () => void; say: (t: string) => void;
}) {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [confirmDel, setConfirmDel] = useState("");
  const [live, setLive] = useState(false);
  useEffect(() => setLive(liveTextEnabled()), []);

  const user = me.kind === "user";
  const q = me.quota;

  async function run(fn: () => Promise<void>) {
    setBusy(true); setErr(null);
    try { await fn(); } catch (e) { setErr(e instanceof ApiError ? e.message : "Something went wrong."); }
    finally { setBusy(false); }
  }

  const sendLink = () => run(async () => {
    const r = await api.magicLink(email.trim());
    setSent(r.message);
  });

  /** Back to a fresh guest; recordings on this device are removed too. */
  async function resetLocal() {
    await clearRecordings();
    try { localStorage.removeItem(GUEST_KEY); } catch {}
    await bootstrap(true);
  }

  const logout = () => run(async () => { await api.logout(); await resetLocal(); say("Signed out"); onClose(); });
  const logoutAll = () => run(async () => {
    const r = await api.logoutAll(); await resetLocal();
    say(`Signed out on ${r.ended} ${r.ended === 1 ? "device" : "devices"}`); onClose();
  });
  const exportData = () => run(async () => {
    const blob = await api.exportData();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = "cachai-export.json"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  });
  const del = () => run(async () => {
    await api.deleteAccount(); await resetLocal();
    say(user ? "Your account and all its data are deleted" : "Your guest data is deleted"); onClose();
  });

  return (
    <div className="sheet-backdrop" role="dialog" aria-modal="true" aria-label="Account">
      <div className="sheet account-sheet">
        <div className="sheet-head">
          <div>
            <h2 className="sheet-title">{user ? "Your account" : "You're a guest"}</h2>
            <p className="sheet-sub">{user ? (me.email ?? "Signed in with GitHub") : "No account needed to practise"}</p>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>

        {q && (
          <p className="sheet-lead">
            AI feedback today: <b>{q.used}</b> of {q.limit} used.
            {!q.ai_available && cfg?.ai.message ? ` ${cfg.ai.message}` : ""}
          </p>
        )}

        {!user && (
          <div className="acct-block">
            <p className="legend">
              Your progress is kept on our server for this browser only and deleted after{" "}
              {cfg?.limits.guest_retention_days ?? 30} days without a visit. Sign in to sync across devices and
              get {cfg?.limits.user_daily ?? 20} AI feedbacks a day instead of {cfg?.limits.guest_daily ?? 3}.
              Your guest progress moves into the account.
            </p>
            {cfg?.auth.magic && (sent ? (
              <p className="acct-ok" role="status">{sent}</p>
            ) : (
              <form className="acct-form" onSubmit={(e) => { e.preventDefault(); if (email.trim()) sendLink(); }}>
                <input type="email" required autoComplete="email" placeholder="you@example.com" value={email}
                  onChange={(e) => setEmail(e.target.value)} aria-label="Email address" maxLength={254} />
                <button className="primary-btn" disabled={busy || !email.trim()}><Mail size={15} /> Email me a link</button>
              </form>
            ))}
            {cfg?.auth.github && (
              <a className="ghost-btn acct-gh" href="/api/auth/github/start">Continue with GitHub</a>
            )}
            {cfg && !cfg.auth.magic && !cfg.auth.github && <p className="legend">Sign-in isn't available yet.</p>}
            <p className="legend small">We only store your email address and your learning data. No passwords.</p>
          </div>
        )}

        <div className="acct-block">
          <label className="acct-toggle">
            <input type="checkbox" checked={live} onChange={(e) => { setLive(e.target.checked); setLiveText(e.target.checked); }} />
            <span>
              <b>Live text while speaking</b>
              <span className="legend small">Uses your browser's built-in speech recognition. In Chrome this sends
                your audio to Google. Off by default; the final transcript is always made on our server.</span>
            </span>
          </label>
        </div>

        <div className="acct-block acct-actions">
          <button className="ghost-btn" onClick={exportData} disabled={busy}><Download size={14} /> Download my data</button>
          {user && <button className="ghost-btn" onClick={logout} disabled={busy}><LogOut size={14} /> Sign out</button>}
          {user && <button className="ghost-btn" onClick={logoutAll} disabled={busy}><LogOut size={14} /> Sign out everywhere</button>}
        </div>

        <div className="acct-block acct-danger">
          <p className="legend">
            {user ? "Delete your account and everything in it: sessions, transcripts, cards, progress. This can't be undone."
              : "Delete all guest data: sessions, transcripts, cards, progress. This can't be undone."}
          </p>
          <div className="acct-form">
            <input value={confirmDel} onChange={(e) => setConfirmDel(e.target.value)} placeholder="Type DELETE"
              aria-label="Type DELETE to confirm" />
            <button className="danger-btn" onClick={del} disabled={busy || confirmDel !== "DELETE"}>
              <Trash2 size={14} /> {user ? "Delete account" : "Delete my data"}
            </button>
          </div>
        </div>

        {err && <p className="speak-error" role="alert">{err}</p>}
        <LegalLinks />
      </div>
    </div>
  );
}
