/**
 * Magic-link landing page. The token arrives in the URL fragment (never sent
 * to a server, so it can't leak into logs or Referer headers) and is only
 * redeemed when the person clicks, so email link scanners can't use it up.
 */
import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import LegalLinks from "@/components/LegalLinks";

export default function Verify() {
  const [token, setToken] = useState<string | null>(null);
  const [state, setState] = useState<"idle" | "busy" | "error">("idle");
  const [err, setErr] = useState("");

  useEffect(() => {
    const t = new URLSearchParams(location.hash.slice(1)).get("token");
    setToken(t);
    history.replaceState(null, "", location.pathname); // drop the token from the address bar
  }, []);

  async function go() {
    if (!token) return;
    setState("busy");
    try {
      await api.verifyMagic(token);
      location.replace("/?signedin=1");
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Something went wrong.");
      setState("error");
    }
  }

  return (
    <main className="legal verify">
      <h1>Sign in to CachAI</h1>
      {token === null ? <p>This link is missing its sign-in code. Request a new one in the app.</p> : (
        <>
          <p>Tap the button to finish signing in on this device.</p>
          <button className="primary-btn" onClick={go} disabled={state === "busy"}>
            {state === "busy" ? "Signing in…" : "Sign in"}
          </button>
          {state === "error" && <p className="speak-error" role="alert">{err} <a href="/">Back to the app</a></p>}
        </>
      )}
      <LegalLinks />
    </main>
  );
}
