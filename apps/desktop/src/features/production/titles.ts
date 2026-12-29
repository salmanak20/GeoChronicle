import type { CSSProperties } from "react";
import type { Clip, HistoryRange, TextPreset, TextStyle } from "../../types/production";
import { makeClip } from "./timelineModel";

/** Title presets and their preview. Layout values match `services/titles.py`, which draws the exported text. */

export const DEFAULT_LINE_HEIGHT = 1.33;
export const MAX_TEXT = 1000;
const FADE_MS = 400;

const BASE: TextStyle = {
  preset: "title", font: "Segoe UI", size: 72, detail_size: 60, color: "#ffffff", bold: false, italic: false, align: "center", anchor: "middle", x: 50, y: 50, width: 80,
  background: "none", background_color: "#000000", background_opacity: 0.7, history: null,
};

export const PRESETS: Record<TextPreset, { name: string; hint: string; text: string; seconds: number; style: TextStyle }> = {
  title: { name: "Opening title", hint: "Large, centered", text: "Documentary title\nA subtitle", seconds: 5, style: { ...BASE, font: "Georgia", size: 120, detail_size: 42 } },
  heading: { name: "Section heading", hint: "Starts a chapter", text: "Section heading", seconds: 4, style: { ...BASE, preset: "heading", font: "Georgia", size: 84 } },
  lower_third: { name: "Lower third", hint: "Name and role", text: "Name\nRole or place", seconds: 5, style: { ...BASE, preset: "lower_third", size: 54, detail_size: 68, bold: true, align: "left", anchor: "bottom", x: 7, y: 88, width: 55, background: "box" } },
  location: { name: "Location label", hint: "Names a place", text: "Location", seconds: 4, style: { ...BASE, preset: "location", size: 46, detail_size: 75, bold: true, color: "#201e18", align: "left", anchor: "top", x: 7, y: 9, width: 60, background: "box", background_color: "#c4a568", background_opacity: 0.92 } },
  date: { name: "Historical date", hint: "Year or full date", text: "14 August 1947", seconds: 4, style: { ...BASE, preset: "date", font: "Georgia", size: 64, italic: true, align: "right", anchor: "top", x: 94, y: 9, width: 60, background: "outline" } },
  caption: { name: "Caption", hint: "Explains the picture", text: "Caption", seconds: 5, style: { ...BASE, preset: "caption", size: 44, detail_size: 100, anchor: "bottom", y: 90, width: 70, background: "outline" } },
  history: { name: "Historical timeline", hint: "Highlights years on a bar", text: "First World War", seconds: 6, style: { ...BASE, preset: "history", size: 50, detail_size: 62, y: 82, background_color: "#c4a568", history: { start: 1900, end: 2000, from_year: 1914, to_year: 1918 } } },
};

export function textClip(preset: TextPreset, text = PRESETS[preset].text): Clip {
  const { seconds, style, name } = PRESETS[preset];
  return makeClip({ kind: "text", label: name, text, text_style: style, start_ms: 0, duration_ms: seconds * 1000, fade_in_ms: FADE_MS, fade_out_ms: FADE_MS });
}

/** Sizes are relative to 1080 lines, so one unit is 1/10.8 of a percent of the shorter side. */
const units = (value: number) => `${value / 10.8}cqmin`;
const rgba = (color: string, opacity: number) => `rgba(${[1, 3, 5].map(index => parseInt(color.slice(index, index + 2), 16)).join(", ")}, ${opacity})`;

export function textLines(text: string): [string, string] {
  const trimmed = text.trim(), end = trimmed.indexOf("\n");
  return end < 0 ? [trimmed, ""] : [trimmed.slice(0, end), trimmed.slice(end + 1)];
}

const letters = (style: TextStyle, lineHeight: number): CSSProperties => ({ fontFamily: `"${style.font}", "Segoe UI", sans-serif`, lineHeight, color: style.color, fontWeight: style.bold ? 700 : 400, fontStyle: style.italic ? "italic" : "normal" });

/** FFmpeg sizes text by its line height and CSS by the em, so the font's own ratio converts between them. */
export function textCss(style: TextStyle, lineHeight: number): { block: CSSProperties; box: CSSProperties | null; detail: CSSProperties } {
  const shift = { left: "0", center: "-50%", right: "-100%" }[style.align], anchor = style.history ? "bottom" : style.anchor, rise = { top: "0", middle: "-50%", bottom: "-100%" }[anchor];
  const size = style.size / lineHeight, outlined = style.background === "outline" && !style.history;
  return {
    block: {
      ...letters(style, lineHeight), left: `${style.x}%`, top: style.history ? `calc(${style.y}% - ${units(26)})` : `${style.y}%`, transform: `translate(${shift}, ${rise})`, maxWidth: `${style.width}%`, textAlign: style.align, fontSize: units(size),
      WebkitTextStroke: outlined ? `${units(style.size * 0.12)} ${style.background_color}` : undefined, paintOrder: "stroke fill",
    },
    box: style.background === "box" && !style.history ? { background: rgba(style.background_color, style.background_opacity), inset: `${units(-style.size * 0.14)} ${units(-style.size * 0.35)}` } : null,
    detail: { fontSize: `${style.detail_size}%` },
  };
}

// ── Historical timeline ─────────────────────────────────────────────────────

const LEFT = 8, WIDTH = 84, CLEARANCE = 14;
export const yearLabel = (year: number) => year < 0 ? `${-year} BCE` : String(year);

/** Explains what is wrong with a range of years, or returns null. */
export function historyProblem({ start, end, from_year, to_year }: HistoryRange): string | null {
  const years = [start, end, from_year, to_year];
  if (years.some(year => !Number.isInteger(year) || year < -10_000 || year > 9999)) return "Use whole years between -10000 and 9999.";
  if (years.includes(0)) return "There is no year 0. Use -1 for 1 BCE.";
  if (start >= end) return "The timeline must end after it starts.";
  return start <= from_year && from_year <= to_year && to_year <= end ? null : "The highlighted years must be in order and inside the timeline.";
}

export function historyLayout(style: TextStyle, years: HistoryRange, lineHeight: number) {
  const at = (year: number) => (year - years.start) / (years.end - years.start), low = at(years.from_year), high = at(years.to_year), centre = (low + high) * 50;
  const period = years.from_year === years.to_year ? yearLabel(years.from_year) : `${yearLabel(years.from_year)} – ${yearLabel(years.to_year)}`;
  const length = `max(${units(14)}, ${(high - low) * 100}%)`;
  const label = (text: string, side: "start" | "end" | "middle", x: number) => ({ text, style: { left: `${x}%`, transform: `translateX(${{ start: "0", middle: "-50%", end: "-100%" }[side]})` } as CSSProperties });
  return {
    bar: { left: `${LEFT}%`, width: `${WIDTH}%`, top: `${style.y}%`, color: style.color } as CSSProperties,
    marker: { left: `clamp(0px, calc(${centre}% - ${length} / 2), calc(100% - ${length}))`, width: length, background: style.background_color } as CSSProperties,
    letters: { ...letters(style, lineHeight), fontSize: units(style.size * style.detail_size / 100 / lineHeight), top: units(22) } as CSSProperties,
    labels: [
      ...(centre > CLEARANCE ? [label(yearLabel(years.start), "start", 0)] : []), ...(centre < 100 - CLEARANCE ? [label(yearLabel(years.end), "end", 100)] : []),
      centre <= CLEARANCE ? label(period, "start", 0) : centre >= 100 - CLEARANCE ? label(period, "end", 100) : label(period, "middle", centre),
    ],
  };
}
