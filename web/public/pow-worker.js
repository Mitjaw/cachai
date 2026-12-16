// Proof-of-work solver (ALTCHA protocol): find n with SHA-256(salt + n) == challenge.
// Runs off the main thread; uses only WebCrypto, nothing leaves the page.
self.onmessage = async (e) => {
  const { challenge, salt, maxnumber } = e.data;
  const enc = new TextEncoder();
  const hex = (buf) => Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, "0")).join("");
  for (let n = 0; n <= maxnumber; n++) {
    const h = hex(await crypto.subtle.digest("SHA-256", enc.encode(salt + n)));
    if (h === challenge) { self.postMessage({ number: n }); return; }
  }
  self.postMessage({ number: null });
};
