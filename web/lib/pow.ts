/** Anti-bot proof of work for guest AI requests. A solution is prepared in
 * the background (e.g. while a topic is on screen) so recording starts
 * without a wait; each solution is single-use. */
import { api, PowSolution } from "./api";

let pending: Promise<PowSolution> | null = null;
let readyAt = 0;
const TTL_MS = 8 * 60 * 1000; // server-side expiry is 10 min

function solve(): Promise<PowSolution> {
  return api.powChallenge().then((c) => new Promise<PowSolution>((resolve, reject) => {
    const w = new Worker("/pow-worker.js");
    w.onmessage = (e) => {
      w.terminate();
      if (e.data.number === null) reject(new Error("pow failed"));
      else resolve({ algorithm: c.algorithm, challenge: c.challenge, salt: c.salt, number: e.data.number, signature: c.signature });
    };
    w.onerror = () => { w.terminate(); reject(new Error("pow worker failed")); };
    w.postMessage({ challenge: c.challenge, salt: c.salt, maxnumber: c.maxnumber });
  }));
}

/** Start solving now if nothing fresh is waiting. */
export function prefetchPow() {
  if (pending && Date.now() - readyAt < TTL_MS) return;
  readyAt = Date.now();
  pending = solve();
  pending.catch(() => { pending = null; });
}

/** Take a solution (solving now if needed). */
export async function takePow(): Promise<PowSolution> {
  prefetchPow();
  const p = pending!;
  pending = null;
  return p;
}
