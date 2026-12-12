// UI walkthrough against a running instance in a phone viewport. Screenshots go to
// argv[2]. Read-only except: it saves session SAVE_ID's words if that
// session is in status "ready" (pass 0 to skip), and toggles one "I know it"
// chip on and off again.
import { chromium } from "playwright";

// CACHAI_URL: where the app runs. CACHAI_RESOLVE: optional Chromium host
// resolver rule, e.g. "MAP cachai.example.com 100.64.0.1" for a VPN-only host.
const HOST = process.env.CACHAI_URL ?? "http://127.0.0.1:3088";
const RESOLVE = process.env.CACHAI_RESOLVE ? [`--host-resolver-rules=${process.env.CACHAI_RESOLVE}`] : [];
const SHOTS = process.argv[2] ?? "/tmp";
const SAVE_ID = +(process.argv[3] ?? 0);
const fails = [];
const ok = (label, cond, extra = "") => { console.log((cond ? "  PASS  " : "  FAIL  ") + label + (!cond && extra ? `   ${extra}` : "")); if (!cond) fails.push(label); };

const browser = await chromium.launch({ args: RESOLVE });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
const page = await ctx.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
await page.goto(HOST, { waitUntil: "networkidle" });
await page.waitForSelector(".topic-prompt:not(.muted)");

// reel
const before = await page.textContent(".topic-prompt");
await page.click(".topic-card");
await page.waitForTimeout(900);
ok("reel shows while drawing", await page.isVisible(".reel"));
await page.screenshot({ path: `${SHOTS}/5-reel-spin.png` });
await page.waitForTimeout(2600);
await page.screenshot({ path: `${SHOTS}/6-reel-land.png` });
await page.waitForSelector(".topic-card", { timeout: 4000 });
const after = await page.textContent(".topic-prompt");
ok("drew a different topic", after !== before, `${before} == ${after}`);
await page.waitForTimeout(600);

// mode picker
await page.click(".mode-btn");
await page.screenshot({ path: `${SHOTS}/7-mode.png` });
await page.click(".mode-opt >> text=Neutral");
ok("mode switched", (await page.textContent(".mode-btn")).includes("Neutral"));
await page.click(".mode-btn"); await page.click(".mode-opt >> text=Chileno");

// cards pane via bottom bar
await page.click('.bar-btn[aria-label="Cards"]');
await page.waitForTimeout(700);
await page.waitForSelector(".section-card");
await page.screenshot({ path: `${SHOTS}/8-cards.png` });
ok("topic groups listed", (await page.$$(".section-card")).length >= 26);
await page.click(".section-card >> text=Chilean");
await page.waitForSelector(".flip-inner");
await page.click(".flip-inner >> nth=0");
await page.waitForTimeout(600);
await page.screenshot({ path: `${SHOTS}/9-group.png` });
const chip = page.locator(".mark-chip").nth(1);
await chip.click(); await page.waitForTimeout(400);
ok("I know it → Learned", (await chip.textContent()).includes("Learned"));
await chip.click(); await page.waitForTimeout(400);
ok("Learned → back to new", (await chip.textContent()).includes("I know it"));
await page.click(".back-btn");

// study
await page.waitForSelector(".study-btn:not(:disabled)");
await page.click(".study-btn");
await page.waitForSelector(".flash-front");
await page.screenshot({ path: `${SHOTS}/10-study-front.png` });
await page.click("text=Show answer");
await page.waitForTimeout(600);
await page.screenshot({ path: `${SHOTS}/11-study-back.png` });
const ivl = await page.$$eval(".rating-ivl", (els) => els.map((e) => e.textContent));
ok("rating buttons show intervals", ivl.length === 4 && ivl.every(Boolean), ivl.join(","));
await page.click('button[aria-label="Close study"]');

// history
await page.click('.bar-btn[aria-label="History"]');
await page.waitForTimeout(800);
await page.screenshot({ path: `${SHOTS}/12-history.png` });
ok("history lists sessions", (await page.$$(".session-row")).length > 0);

if (SAVE_ID) {
  await page.goto(HOST, { waitUntil: "networkidle" });
  await page.click('.bar-btn[aria-label="History"]');
  await page.waitForTimeout(700);
  const rows = await page.$$(".session-row");
  // open the session with SAVE_ID via the API order (newest first)
  const list = await (await fetch(`${HOST}/api/sessions`)).json();
  await rows[list.findIndex((s) => s.id === SAVE_ID)].click();
  await page.waitForSelector(".detail");
  await page.screenshot({ path: `${SHOTS}/13-detail.png` });
  await page.click("text=Choose words to add");
  await page.waitForSelector(".fb-item");
  await page.screenshot({ path: `${SHOTS}/14-review.png`, fullPage: false });
  await page.click(".fb-item >> nth=4"); // untick the last one
  const label = await page.textContent(".sheet-foot .primary-btn");
  ok("button counts selected words", label.includes("Add 4 words"), label);
  await page.click(".sheet-foot .primary-btn");
  await page.waitForSelector(".saved-note");
  await page.screenshot({ path: `${SHOTS}/15-saved.png` });
  ok("saved note mentions linking existing card 'harto'", (await page.textContent(".saved-note")).includes("already in your deck"));
  await page.click("text=Done");
  await page.click('.bar-btn[aria-label="Cards"]');
  await page.waitForTimeout(800);
  ok("session group appears under Sessions", (await page.$$(".section-card")).length >= 27);
  await page.screenshot({ path: `${SHOTS}/16-cards-with-session.png` });
}

ok("no page errors", errors.length === 0, errors.join(" | "));
await browser.close();
process.exit(fails.length ? 1 : 0);
