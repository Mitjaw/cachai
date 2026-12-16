// Browser smoke test through Caddy: strict CSP doesn't break the app, a guest
// gets no cookies at all, only first-party requests, PoW + recording + local
// playback work, legal pages and the magic-link page render.
//   CACHAI_URL=https://sourcehacks.wilmstech.com node tests/browser_smoke.mjs [screenshotDir]
import { chromium } from "playwright";
import path from "node:path";

const HOST = process.env.CACHAI_URL ?? "https://sourcehacks.wilmstech.com";
const SHOTS = process.argv[2] ?? "/tmp";
const wav = process.env.CACHAI_WAV ?? path.join(path.dirname(new URL(import.meta.url).pathname), "sample_es.wav");
const origin = new URL(HOST).origin;
let fails = 0;
const check = (name, ok, info = "") => { console.log(`${ok ? "PASS" : "FAIL"} ${name}${info ? `  [${info}]` : ""}`); if (!ok) fails++; };

const browser = await chromium.launch({ args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${wav}`] });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
await ctx.grantPermissions(["microphone"], { origin });
await ctx.addInitScript(() => {
  window.__csp = [];
  document.addEventListener("securitypolicyviolation", (e) => window.__csp.push(`${e.violatedDirective} ${e.blockedURI}`));
});
const page = await ctx.newPage();
const errors = [], foreign = new Set();
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
page.on("request", (r) => { const u = new URL(r.url()); if (!["data:", "blob:"].includes(u.protocol) && u.origin !== origin) foreign.add(u.origin); });

await page.goto(HOST, { waitUntil: "networkidle" });
await page.waitForSelector(".draw-btn:not([disabled])", { timeout: 20000 });
check("app boots as guest", !!(await page.evaluate(() => localStorage.getItem("cachai-guest"))));
check("guest has no cookies", (await ctx.cookies()).length === 0, JSON.stringify((await ctx.cookies()).map((c) => c.name)));
const fonts = await page.evaluate(() => [...document.fonts].filter((f) => f.status === "loaded").map((f) => f.family));
check("self-hosted fonts load under CSP", fonts.length > 0, fonts.join(","));
await page.screenshot({ path: `${SHOTS}/smoke-1-speak.png` });

// Account sheet (History pane)
await page.evaluate(() => document.querySelector(".pager").scrollTo({ left: 0 }));
await page.waitForTimeout(600);
await page.click(".acct-btn");
await page.waitForSelector(".account-sheet");
check("account sheet for guests", (await page.textContent(".account-sheet")).includes("You're a guest"));
await page.screenshot({ path: `${SHOTS}/smoke-2-account.png` });
await page.click(".account-sheet .icon-btn");
await page.evaluate(() => { const p = document.querySelector(".pager"); p.scrollTo({ left: p.clientWidth }); });
await page.waitForTimeout(800);

await page.click(".draw-btn");
await page.waitForSelector("button.mic:not([disabled])", { timeout: 20000 });
// Record ~10 s with the fake mic (guest → proof of work first)
const created = page.waitForResponse((r) => r.url().endsWith("/api/sessions") && r.request().method() === "POST", { timeout: 30000 });
await page.click("button.mic");
const resp = await created;
check("guest recording starts (PoW solved in worker)", resp.status() === 200, String(resp.status()));
const sid = (await resp.json()).id;
await page.waitForTimeout(10000);
await page.click("button.mic");
await page.waitForSelector(".fb-list, .stage-error", { timeout: 180000 });
const fbText = await page.textContent(".sheet");
check("feedback shown with AI disclaimer", fbText.includes("AI feedback can be wrong"), fbText.slice(0, 80));
await page.screenshot({ path: `${SHOTS}/smoke-3-feedback.png` });
const stored = await page.evaluate((id) => new Promise((res) => {
  const r = indexedDB.open("cachai");
  r.onsuccess = () => { const g = r.result.transaction("recordings").objectStore("recordings").get(id); g.onsuccess = () => res(g.result ? g.result.size : 0); g.onerror = () => res(-1); };
  r.onerror = () => res(-2);
}), sid);
check("recording kept locally for playback", stored > 1000, `${stored} bytes`);

// Legal pages + magic-link landing
for (const p of ["/legal/impressum", "/legal/datenschutz", "/legal/terms"]) {
  await page.goto(HOST + p, { waitUntil: "networkidle" });
  check(`legal page ${p}`, (await page.textContent("main")).includes("needs review"));
}
check("storage table in privacy policy", (await (await page.goto(HOST + "/legal/datenschutz")).text()).includes("__Host-cachai_session"));
await page.goto(HOST + "/auth/verify#token=" + "x".repeat(43), { waitUntil: "networkidle" });
check("verify page drops token from URL", !page.url().includes("token"), page.url());
await page.click("main .primary-btn");
await page.waitForSelector("main .speak-error");
check("invalid magic link shows an error", (await page.textContent("main .speak-error")).includes("invalid"));

const csp = await page.evaluate(() => window.__csp);
check("no CSP violations", csp.length === 0, csp.join(" | "));
check("no JS errors", errors.filter((e) => !e.includes("400")).length === 0, errors.join(" | ").slice(0, 300));
check("only first-party requests", foreign.size === 0, [...foreign].join(","));
await browser.close();
console.log(fails ? `${fails} failed` : "all passed");
process.exit(fails ? 1 : 0);
