"use client";
import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import { Mode, MODE_LABEL } from "@/lib/api";

const DESC: Record<Mode, string> = {
  chileno: "Colloquial, chilenismos welcome",
  neutral: "Standard Latin American Spanish",
  profesional: "Formal, work-ready vocabulary",
};

export default function ModePicker({ mode, onChange, disabled }: { mode: Mode; onChange: (m: Mode) => void; disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [open]);
  return (
    <div className="mode-picker" ref={ref}>
      <button className="mode-btn" onClick={() => setOpen((o) => !o)} disabled={disabled} aria-expanded={open} aria-haspopup="menu">
        {MODE_LABEL[mode]} <ChevronDown size={13} />
      </button>
      {open && (
        <div className="mode-menu" role="menu">
          {(Object.keys(MODE_LABEL) as Mode[]).map((m) => (
            <button key={m} role="menuitemradio" aria-checked={m === mode} className={`mode-opt ${m === mode ? "on" : ""}`}
              onClick={() => { onChange(m); setOpen(false); }}>
              <span className="mode-opt-text">
                <b>{MODE_LABEL[m]}</b>
                <span>{DESC[m]}</span>
              </span>
              {m === mode && <Check size={15} />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
