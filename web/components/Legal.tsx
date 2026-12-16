import Head from "next/head";
import LegalLinks from "./LegalLinks";

export function Draft() {
  return (
    <p className="legal-draft" role="note">
      ENTWURF – needs review. Platzhalter in [ECKIGEN KLAMMERN] müssen vor dem Livegang ersetzt und der Text
      rechtlich geprüft werden.
    </p>
  );
}

export default function Legal({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <main className="legal">
      <Head><title>{`${title} · CachAI`}</title><meta name="robots" content="noindex, nofollow, noarchive, nosnippet" /></Head>
      <p><a href="/">← CachAI</a></p>
      <h1>{title}</h1>
      <Draft />
      {children}
      <LegalLinks />
    </main>
  );
}

/** Every cookie and storage entry the site uses. Single source for the
 * privacy policy; keep in sync with docs/STORAGE.md. */
export const STORAGE: { name: string; kind: string; purpose: string; lifetime: string; party: string }[] = [
  { name: "__Host-cachai_session", kind: "Cookie (HttpOnly, Secure, SameSite=Lax)",
    purpose: "Hält Sie angemeldet (nur mit Konto). Enthält eine zufällige Sitzungs-ID; die Sitzung liegt auf unserem Server.",
    lifetime: "max. 30 Tage; nach 7 Tagen Inaktivität serverseitig ungültig; Abmelden löscht sie sofort", party: "Erstanbieter" },
  { name: "__Host-cachai_oauth", kind: "Cookie (HttpOnly, Secure, SameSite=Lax)",
    purpose: "Schutz des GitHub-Logins vor Fälschung (state-Prüfung). Nur während einer GitHub-Anmeldung.",
    lifetime: "10 Minuten, wird nach der Anmeldung gelöscht", party: "Erstanbieter" },
  { name: "cachai-guest", kind: "localStorage",
    purpose: "Signiertes Gast-Token, damit Ihr Lernfortschritt ohne Konto erhalten bleibt.",
    lifetime: "bis Sie es löschen, sich anmelden (Übernahme ins Konto) oder Ihre Gastdaten löschen", party: "Erstanbieter" },
  { name: "habla-mode", kind: "localStorage", purpose: "Ihr gewählter Sprachstil (Chileno/Neutral/Profesional).",
    lifetime: "bis Sie es löschen", party: "Erstanbieter" },
  { name: "cachai-live-text", kind: "localStorage", purpose: "Ihre Einstellung „Live-Text beim Sprechen“ (nur wenn eingeschaltet).",
    lifetime: "bis Sie es ausschalten oder löschen", party: "Erstanbieter" },
  { name: "cachai › recordings", kind: "IndexedDB",
    purpose: "Ihre eigenen Aufnahmen, damit Sie sie im Verlauf anhören können. Sie bleiben nur auf Ihrem Gerät.",
    lifetime: "bis Sie sie löschen, sich abmelden oder Ihre Daten löschen", party: "Erstanbieter" },
];

export function StorageTable() {
  return (
    <div className="legal-table-wrap">
      <table className="legal-table">
        <thead><tr><th>Name</th><th>Art</th><th>Zweck</th><th>Speicherdauer</th><th>Anbieter</th></tr></thead>
        <tbody>
          {STORAGE.map((s) => (
            <tr key={s.name}><td><code>{s.name}</code></td><td>{s.kind}</td><td>{s.purpose}</td><td>{s.lifetime}</td><td>{s.party}</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
