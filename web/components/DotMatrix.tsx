"use client";
/**
 * The thinking indicator: a 5×5 grid of pixels in a forest pill, cycling
 * through small patterns (a pulse growing out of the centre, a comet running
 * the border, a sparkle), with the label shimmering beside it. Built here in
 * the app's colours, inspired by the "Thinking" clip.
 */
import { useEffect, useState } from "react";

const N = 5;
type Frame = number[]; // 25 brightness values 0..1

const idx = (x: number, y: number) => y * N + x;
const blank = (): Frame => new Array(N * N).fill(0);

function ring(r: number, v = 1): Frame {
  const f = blank();
  for (let y = 0; y < N; y++) for (let x = 0; x < N; x++)
    if (Math.max(Math.abs(x - 2), Math.abs(y - 2)) === r) f[idx(x, y)] = v;
  return f;
}
const merge = (...fs: Frame[]) => fs.reduce((a, b) => a.map((v, i) => Math.max(v, b[i])), blank());

// border path for the comet, clockwise from the top-left
const BORDER: [number, number][] = [];
for (let x = 0; x < N; x++) BORDER.push([x, 0]);
for (let y = 1; y < N; y++) BORDER.push([N - 1, y]);
for (let x = N - 2; x >= 0; x--) BORDER.push([x, N - 1]);
for (let y = N - 2; y > 0; y--) BORDER.push([0, y]);

function buildFrames(): Frame[] {
  const out: Frame[] = [];
  // pulse out of the centre, twice
  for (let k = 0; k < 2; k++) {
    out.push(ring(0), merge(ring(1), ring(0, 0.35)), merge(ring(2), ring(1, 0.35)), ring(2, 0.35));
  }
  // comet around the border with a fading tail
  for (let i = 0; i < BORDER.length; i++) {
    const f = blank();
    for (let tail = 0; tail < 5; tail++) {
      const [x, y] = BORDER[(i - tail + BORDER.length) % BORDER.length];
      f[idx(x, y)] = Math.max(f[idx(x, y)], 1 - tail * 0.22);
    }
    f[idx(2, 2)] = 0.25;
    out.push(f);
  }
  // sparkle
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  for (let k = 0; k < 8; k++) {
    const f = blank();
    for (let j = 0; j < 4; j++) f[Math.floor(rnd() * 25)] = rnd() < 0.5 ? 1 : 0.5;
    out.push(f);
  }
  return out;
}
const FRAMES = buildFrames();

export default function DotMatrix({ label }: { label: string }) {
  const [i, setI] = useState(0);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const t = window.setInterval(() => setI((n) => (n + 1) % FRAMES.length), 115);
    return () => window.clearInterval(t);
  }, []);
  const f = FRAMES[i];
  return (
    <div className="dm" role="status">
      <span className="dm-grid" aria-hidden="true">
        {f.map((v, k) => <i key={k} style={{ ["--v" as string]: v }} />)}
      </span>
      <span className="dm-label">{label}</span>
    </div>
  );
}
