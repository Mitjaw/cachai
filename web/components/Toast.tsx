"use client";
import { useEffect } from "react";
import { Check } from "lucide-react";

/** One short confirmation above the bottom bar; gone after a few seconds. */
export default function Toast({ msg, onDone }: { msg: { text: string; n: number } | null; onDone: () => void }) {
  useEffect(() => {
    if (!msg) return;
    const t = window.setTimeout(onDone, 3200);
    return () => window.clearTimeout(t);
  }, [msg, onDone]);
  if (!msg) return null;
  return (
    <div className="toast" role="status" key={msg.n}>
      <Check size={16} strokeWidth={3} aria-hidden="true" /> {msg.text}
    </div>
  );
}
