import { useEffect, useState } from "react";

/** A seconds field that applies on Enter or when leaving it, so half-typed values are never used. */
export function SecondsField({ label, value, onChange, min = 0, max, disabled }: { label: string; value: number; onChange: (ms: number) => void; min?: number; max?: number; disabled?: boolean }) {
  const shown = String(Number((value / 1000).toFixed(3)));
  const [text, setText] = useState(shown);
  useEffect(() => setText(shown), [shown]);
  const apply = () => {
    const seconds = Number(text);
    if (!text.trim() || !Number.isFinite(seconds)) { setText(shown); return; }
    const ms = Math.round(Math.max(min, Math.min(max ?? Infinity, seconds * 1000)));
    if (ms !== value) onChange(ms);
    setText(String(Number((ms / 1000).toFixed(3))));
  };
  return <label className="form-field"><span>{label}</span><input type="number" step="0.1" min={min / 1000} max={max === undefined ? undefined : max / 1000} value={text} disabled={disabled} onChange={event => setText(event.target.value)} onBlur={apply} onKeyDown={event => { if (event.key === "Enter") apply(); }} /></label>;
}

/** A slider with its value beside the label. Double-clicking returns it to its normal value. */
export function Slider({ label, value, min, max, step = 1, unit = "", normal, onChange }: { label: string; value: number; min: number; max: number; step?: number; unit?: string; normal?: number; onChange: (value: number) => void }) {
  return <label className="form-field"><span>{label} · {Math.round(value * 10) / 10}{unit}</span><input type="range" aria-label={label} min={min} max={max} step={step} value={value} title={normal === undefined ? undefined : "Double-click to reset"} onChange={event => onChange(Number(event.target.value))} onDoubleClick={() => { if (normal !== undefined && normal !== value) onChange(normal); }} /></label>;
}

const PATHS = {
  eye: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z", eyeOff: "M4 4l16 16 M9.5 5.4A10 10 0 0 1 12 5c6 0 10 7 10 7a18 18 0 0 1-3 3.6 M6 7.5A17 17 0 0 0 2 12s4 7 10 7a10 10 0 0 0 4-.9",
  sound: "M4 9v6h4l5 4V5L8 9z M16 9a4 4 0 0 1 0 6 M18.5 6.5a8 8 0 0 1 0 11", soundOff: "M4 9v6h4l5 4V5L8 9z M17 9l5 6 M22 9l-5 6",
  lock: "M6 11h12v9H6z M8.5 11V8a3.5 3.5 0 0 1 7 0v3", unlock: "M6 11h12v9H6z M8.5 11V8a3.5 3.5 0 0 1 6.8-1.2", more: "M5 12h.01 M12 12h.01 M19 12h.01", close: "M6 6l12 12 M18 6L6 18",
};
export const Glyph = ({ name }: { name: keyof typeof PATHS }) => <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={name === "more" ? 4 : 2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={PATHS[name]} /></svg>;
