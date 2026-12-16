# Everything CachAI stores in the browser

Checked 2026-12-16 with a code search (`localStorage`, `sessionStorage`,
`indexedDB`, `document.cookie`) and in a real browser: a guest has **no
cookies at all**, and there are no third-party requests (fonts are self-hosted
and analytics is first-party). Keep this table in sync with `STORAGE` in
`web/components/Legal.tsx`, which renders it in the Datenschutzerklärung.

| Name | Type | Set by | Purpose | Lifetime | Strictly necessary? (§ 25 Abs. 2 Nr. 2 TDDDG) |
|---|---|---|---|---|---|
| `__Host-cachai_session` | Cookie: HttpOnly, Secure, SameSite=Lax, Path=/, no Domain | API, only after sign-in | Random session ID; the session is held in Postgres (stored as a SHA-256 hash) | Max-Age 30 days (absolute); invalid server-side after 7 days idle; deleted on logout | Yes: the sign-in the user asked for |
| `__Host-cachai_oauth` | Cookie: HttpOnly, Secure, SameSite=Lax, Path=/, no Domain | API, only while signing in with GitHub | Binds the OAuth `state` to this browser (login CSRF) | 10 minutes; cleared by the callback | Yes: part of the sign-in |
| `cachai-guest` | localStorage | Frontend | HMAC-signed guest token (`g1.<id>.<nonce>.<sig>`), sent as the `X-Guest-Token` header so progress survives without an account | Until cleared, imported into an account, or the guest data is deleted (the server deletes inactive guests after 30 days) | Yes: the core function (saving the deck) |
| `habla-mode` | localStorage | Frontend | Chosen register (Chileno / Neutral / Profesional) | Until cleared | Yes: a setting the user picked |
| `cachai-live-text` | localStorage | Frontend, only when switched on | Opt-in for live captions (browser speech recognition) | Until switched off | Yes: a setting the user picked |
| `cachai` › `recordings` | IndexedDB | Frontend, after the first recording | The user's own recordings, for playback in History; **never uploaded again, the server keeps no audio** | Until deleted in History, at sign-out, or with "delete my data" | Yes: the playback feature the user uses |

Not stored: no tracking cookies, no analytics IDs, no fingerprinting, no
CSRF cookie (the CSRF token comes from `/api/me` and is kept in memory only),
and nothing in sessionStorage.

## Analytics (Umami, self-hosted)

- Loaded from `/u/script.js` (first party), only when `UMAMI_WEBSITE_ID` is set
  **and** the browser sends neither Do-Not-Track nor Global Privacy Control.
  The tracker is also started with `data-do-not-track="true"`.
- Writes nothing to the device. It only reads the optional
  `localStorage["umami.disabled"]` opt-out flag; reading isn't storing, but see
  the residual-risk note in LAUNCH_REPORT.md.
- Search strings and hashes are excluded (`data-exclude-search`,
  `data-exclude-hash`), so `?signin_error` and magic-link fragments never reach it.
- Server side, Umami stores no IP address. Its visitor ID is a salted hash that
  rotates monthly.
