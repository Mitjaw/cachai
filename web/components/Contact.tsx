import { useEffect, useState } from "react";

/** Operator contact for the legal pages. The details live in the server's
 *  .env and arrive from /api/legal/contact after the page loads, so they are
 *  neither in the static HTML (which most crawlers read) nor in the public repo.
 *  The e-mail address appears only after a click. */
type Info = { name: string; street: string; city: string; country: string; email_b64: string };

let cache: Promise<Info | null> | null = null;
function load(): Promise<Info | null> {
  cache ??= fetch("/api/legal/contact", { credentials: "omit" })
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null);
  return cache;
}

function useContact() {
  const [info, setInfo] = useState<Info | null | undefined>(undefined);
  useEffect(() => { load().then(setInfo); }, []);
  return info;
}

function decode(b64: string): string {
  return new TextDecoder().decode(Uint8Array.from(atob(b64), (c) => c.charCodeAt(0)));
}

export function Email() {
  const info = useContact();
  const [shown, setShown] = useState(false);
  if (!info) return <span>{info === null ? "(nicht verfügbar)" : "…"}</span>;
  if (!shown) return <button type="button" className="link-btn" onClick={() => setShown(true)}>E-Mail-Adresse anzeigen</button>;
  const email = decode(info.email_b64);
  return <a href={`mailto:${email}`}>{email}</a>;
}

/** Name and postal address, as a block (Impressum) or inline (Datenschutz). */
export function Address({ inline = false }: { inline?: boolean }) {
  const info = useContact();
  if (info === undefined) return <span>Kontaktdaten werden geladen…</span>;
  if (info === null) return <span>Kontaktdaten sind gerade nicht verfügbar. Bitte laden Sie die Seite neu.</span>;
  if (inline) return <span data-nosnippet>{info.name}, {info.street}, {info.city}, {info.country}</span>;
  return (
    <span data-nosnippet>
      {info.name}<br />{info.street}<br />{info.city}<br />{info.country}
    </span>
  );
}
