/** Settings the user chooses, kept in localStorage on this device. */
export const PREF_MODE = "habla-mode";
export const PREF_LIVE = "cachai-live-text";

/** Live text uses the browser's own speech service (in Chrome that sends
 * audio to Google), so it is off unless the user turns it on. */
export function liveTextEnabled(): boolean {
  try { return localStorage.getItem(PREF_LIVE) === "1"; } catch { return false; }
}
export function setLiveText(on: boolean) {
  try { on ? localStorage.setItem(PREF_LIVE, "1") : localStorage.removeItem(PREF_LIVE); } catch {}
}
