// End-to-end against a running instance, mobile viewport, a Spanish WAV fed in as the mic.
// Records RECORD_S seconds, stops, and checks that the server produced a
// transcript. Creates one real session row (visible in History).
//   node tests/e2e_record.mjs [seconds] [screenshotDir]
import { chromium } from "playwright";
import path from "node:path";

// CACHAI_URL: where the app runs. CACHAI_RESOLVE: optional Chromium host
// resolver rule, e.g. "MAP cachai.example.com 100.64.0.1" for a VPN-only host.
const HOST = process.env.CACHAI_URL ?? "http://127.0.0.1:3088";
const RESOLVE = process.env.CACHAI_RESOLVE ? [`--host-resolver-rules=${process.env.CACHAI_RESOLVE}`] : [];
const RECORD_S = +(process.argv[2] ?? 25);
const SHOTS = process.argv[3] ?? "/tmp";
// A Spanish speech WAV used as the fake mic (not in the repo; bring your own).
const wav = process.env.CACHAI_WAV ?? path.join(path.dirname(new URL(import.meta.url).pathname), "sample_es.wav");

const browser = await chromium.launch({
  args: [
    "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
    `--use-file-for-fake-audio-capture=${wav}`,
    ...RESOLVE,
  ],
});
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
await ctx.grantPermissions(["microphone"], { origin: HOST });
const page = await ctx.newPage();
const logs = [];
page.on("console", (m) => logs.push(`[${m.type()}] ${m.text()}`));
page.on("pageerror", (e) => logs.push(`[pageerror] ${e.message}`));

await page.goto(HOST, { waitUntil: "networkidle" });
await page.waitForSelector(".topic-prompt:not(.muted)");
await page.screenshot({ path: `${SHOTS}/1-speak.png` });

const sessionReq = page.waitForResponse((r) => r.url().endsWith("/api/sessions") && r.request().method() === "POST");
await page.click("button.mic");
const sid = (await (await sessionReq).json()).id;
console.log("session", sid);
await page.waitForTimeout(8000);
await page.screenshot({ path: `${SHOTS}/2-recording.png` });
await page.waitForTimeout((RECORD_S - 8) * 1000);
const t0 = Date.now();
await page.click("button.mic");
await page.waitForSelector(".sheet");
await page.screenshot({ path: `${SHOTS}/3-sheet-pending.png` });

let s;
for (let i = 0; i < 120; i++) {
  s = await (await fetch(`${HOST}/api/sessions/${sid}`)).json().catch(() => null);
  if (s && !["recording", "transcribing"].includes(s.status)) break;
  await new Promise((r) => setTimeout(r, 1000));
}
console.log(`stop → transcript: ${((Date.now() - t0) / 1000).toFixed(1)}s, status=${s.status}, duration=${s.duration_s?.toFixed(1)}s`);
console.log("transcript:", (s.transcript ?? "").slice(0, 300));
await page.waitForTimeout(1500);
await page.screenshot({ path: `${SHOTS}/4-sheet-after.png` });
console.log(logs.filter((l) => !l.includes("Download the React DevTools")).join("\n"));
await browser.close();
process.exit(s.transcript && s.transcript.length > 20 ? 0 : 1);
