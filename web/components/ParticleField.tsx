"use client";
/**
 * The speaking visual: a dot-matrix field that rises from the bottom of the
 * screen while the mic is open and moves with the voice.
 *
 * Each column of dots is driven by one slice of the live spectrum (low
 * frequencies in the middle, higher ones toward the edges, mirrored), so
 * vowels swell the centre and sibilants ripple the sides. Columns rise fast
 * and fall slowly, like a level meter. Dots are dense and dark at the base
 * and burn toward sun yellow at the crest; loud syllables throw sparks that
 * drift up and fade, snapped to the same grid so everything reads as pixels.
 * In silence the field keeps a low breathing swell, so you can see it's
 * listening. Fades in on start, sinks away on stop.
 */
import { useEffect, useRef } from "react";

type Props = { active: boolean; getAnalyser: () => AnalyserNode | undefined; level: number };

const CELL = 8;          // css px between dot centres
const DOT = 4.4;         // dot size
const MAX_FRAC = 0.92;   // tallest column, as a share of the canvas height

// forest → light forest → sun, by height within a column
const STOPS: [number, [number, number, number]][] = [
  [0, [20, 63, 47]], [0.45, [31, 94, 70]], [0.72, [61, 153, 112]], [0.9, [255, 194, 31]], [1, [255, 226, 140]],
];
function colorAt(f: number): [number, number, number] {
  for (let i = 1; i < STOPS.length; i++) {
    if (f <= STOPS[i][0]) {
      const [a, ca] = STOPS[i - 1], [b, cb] = STOPS[i];
      const t = (f - a) / (b - a);
      return [ca[0] + (cb[0] - ca[0]) * t, ca[1] + (cb[1] - ca[1]) * t, ca[2] + (cb[2] - ca[2]) * t];
    }
  }
  return STOPS[STOPS.length - 1][1];
}
// cheap stable per-cell noise for the dithered texture
function hash(x: number, y: number) {
  const h = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
  return h - Math.floor(h);
}

type Spark = { x: number; y: number; vy: number; vx: number; life: number; max: number; hot: boolean };

export default function ParticleField({ active, getAnalyser, level }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const activeRef = useRef(active);
  const levelRef = useRef(level);
  activeRef.current = active;
  levelRef.current = level;
  const running = useRef(false);
  const startLoop = useRef<() => void>(() => {});

  useEffect(() => {
    const el = canvas.current!;
    const ctx = el.getContext("2d")!;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let w = 0, h = 0, cols = 0, rows = 0, dpr = 1;
    let heights = new Float32Array(0);
    let sparks: Spark[] = [];
    let fade = 0;            // 0..1 global presence
    let raf = 0, last = 0, t = 0;
    let freq: Uint8Array<ArrayBuffer> = new Uint8Array(256);
    let peak = 0.4;          // adaptive gain: recent loudest column, slowly decaying

    const resize = () => {
      const r = el.getBoundingClientRect();
      dpr = Math.min(2, window.devicePixelRatio || 1);
      w = r.width; h = r.height;
      el.width = Math.round(w * dpr); el.height = Math.round(h * dpr);
      cols = Math.ceil(w / CELL) + 1;
      rows = Math.ceil(h / CELL);
      const next = new Float32Array(cols);
      next.set(heights.subarray(0, Math.min(cols, heights.length)));
      heights = next;
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(el);

    const frame = (now: number) => {
      const dt = last ? Math.min(0.05, (now - last) / 1000) : 0.016;
      last = now; t += dt;
      const on = activeRef.current;
      fade += ((on ? 1 : 0) - fade) * Math.min(1, dt * (on ? 5 : 2.2));

      const an = on ? getAnalyser() : undefined;
      let bins = 0;
      if (an) {
        if (freq.length !== an.frequencyBinCount) freq = new Uint8Array(an.frequencyBinCount);
        an.getByteFrequencyData(freq);
        bins = freq.length;
      }
      const lvl = on ? levelRef.current : 0;
      const centre = (cols - 1) / 2;
      // voice lives roughly in bins 1..42 (≈90 Hz – 4 kHz at 48 kHz, fft 512)
      const binHi = Math.min(42, bins - 1);

      // the bottom bar covers roughly this share of the field: rest above it
      const floor = Math.min(0.3, 96 / Math.max(1, h));
      let frameMax = 0;
      // 1. targets per column
      for (let c = 0; c < cols; c++) {
        const d = Math.abs(c - centre) / centre;              // 0 centre … 1 edge
        let v = 0;
        if (bins) {
          const b = 1 + d * (binHi - 1);
          const b0 = Math.floor(b), f = b - b0;
          v = ((freq[b0] ?? 0) * (1 - f) + (freq[b0 + 1] ?? 0) * f) / 255;
          v = Math.max(0, v - 0.16) / 0.84;                    // cut the noise floor
          frameMax = Math.max(frameMax, v);
          v = Math.min(1, v / Math.max(0.32, peak));            // adaptive gain
          v = Math.pow(v, 1.15);
        } else v = Math.min(1, lvl * 1.4);
        const env = 0.35 + 0.65 * (1 - d * d);                 // mound in the middle
        const breathe = floor + 0.05 + 0.035 * Math.sin(t * 1.4 + c * 0.32) + 0.022 * Math.sin(t * 0.7 - c * 0.11);
        const target = on ? Math.min(MAX_FRAC, breathe + (v * 0.72 + lvl * 0.18) * env * (MAX_FRAC - floor)) : 0;
        const cur = heights[c];
        const k = target > cur ? (reduced ? 0.12 : 0.42) : (reduced ? 0.04 : 0.075);
        heights[c] = cur + (target - cur) * k;
        // sparks off a rising, tall-ish crest
        if (!reduced && on && target - cur > 0.07 && target > floor + 0.2 && Math.random() < 0.12 && sparks.length < 60) {
          const life = 0.35 + Math.random() * 0.55;
          sparks.push({ x: c, y: heights[c] * rows + 1, vy: 3 + Math.random() * 6, vx: (Math.random() - 0.5) * 1.2,
            life, max: life, hot: Math.random() < 0.7 });
        }
      }
      peak = Math.max(frameMax, peak * (1 - dt * 0.35));
      // light neighbour smoothing so the crest reads as one surface
      for (let c = 1; c < cols - 1; c++) heights[c] = heights[c] * 0.6 + (heights[c - 1] + heights[c + 1]) * 0.2;

      // 2. draw
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);
      if (fade > 0.004) {
        const shimmer = Math.floor(t * 9);
        for (let c = 0; c < cols; c++) {
          const colH = heights[c] * rows * fade;
          const top = Math.ceil(colH);
          const x = c * CELL - CELL / 2 + (CELL - DOT) / 2;
          for (let r = 0; r < top; r++) {
            const f = colH > 0 ? (r + 1) / colH : 0;          // 0 base … 1 crest
            const partial = r + 1 > colH ? colH - r : 1;       // the crest dot fades in
            const n = hash(c, r);
            // dither: lower rows thin out, a slow twinkle runs through the field
            const crest = top - r <= 2;                         // the ridge is always lit
            const density = 0.6 + 0.4 * Math.pow(Math.min(1, f), 1.2);
            const tw = !crest && hash(c + shimmer * 0.37, r) > 0.93 ? 0.5 : 1;
            if (!crest && n > density) continue;
            const [cr, cg, cb] = colorAt(Math.min(1, f));
            const a = (0.2 + 0.8 * Math.pow(Math.min(1, f), 1.4)) * partial * tw * fade;
            ctx.fillStyle = `rgba(${cr | 0},${cg | 0},${cb | 0},${a.toFixed(3)})`;
            const y = h - (r + 1) * CELL + (CELL - DOT) / 2;
            ctx.fillRect(x, y, DOT, DOT);
          }
        }
        // sparks, snapped to the grid
        sparks = sparks.filter((s) => (s.life -= dt) > 0);
        for (const s of sparks) {
          s.y += s.vy * dt; s.x += s.vx * dt; s.vy *= 0.985;
          const a = Math.min(1, (s.life / s.max) * 1.6) * fade;
          const gx = Math.round(s.x), gy = Math.round(s.y);
          ctx.fillStyle = s.hot ? `rgba(255,194,31,${a.toFixed(3)})` : `rgba(61,153,112,${(a * 0.85).toFixed(3)})`;
          ctx.fillRect(gx * CELL - CELL / 2 + (CELL - DOT) / 2, h - (gy + 1) * CELL + (CELL - DOT) / 2, DOT, DOT);
        }
      } else if (!on) {
        sparks = [];
        running.current = false;
        last = 0;
        return; // fully faded out: stop the loop until active again
      }
      raf = requestAnimationFrame(frame);
    };

    startLoop.current = () => {
      if (running.current) return;
      running.current = true;
      last = 0;
      raf = requestAnimationFrame(frame);
    };
    if (activeRef.current) startLoop.current();
    return () => { cancelAnimationFrame(raf); running.current = false; ro.disconnect(); };
  }, [getAnalyser]);

  useEffect(() => { if (active) startLoop.current(); }, [active]);

  return <canvas ref={canvas} className="particle-field" aria-hidden="true" />;
}
