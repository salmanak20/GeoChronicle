import type { Clip, Effects, Look, Placement, TimelineContent } from "../../types/production";
import type { AssetMap } from "./timelineModel";

/** Clip effects for the live preview. The formulas match `services/effects.py`; both are tested against `packages/contracts/clip-effects.json`. */

const STILL: Placement = { scale: 1, x: 0, y: 0 };
export const NEUTRAL: Effects = { placement: STILL, move_to: null, easing: "smooth", opacity: 1, brightness: 0, contrast: 0, saturation: 0, temperature: 0, look: "none", transition: "crossfade" };
export const LOOKS: Record<Look, string> = { none: "Natural", warm: "Warm documentary", cool: "Cool", faded: "Faded archive", sepia: "Sepia", monochrome: "Black and white" };

// ── Color ───────────────────────────────────────────────────────────────────

/** Rows for red, green, and blue; the fourth column is a constant. */
export type Matrix = number[][];
const gains = (red: number, green: number, blue: number): Matrix => [[red, 0, 0, 0], [0, green, 0, 0], [0, 0, blue, 0]];
const saturation = (amount: number): Matrix => [0, 1, 2].map(row => [...[0.2126, 0.7152, 0.0722].map((luma, column) => (1 - amount) * luma + (row === column ? amount : 0)), 0]);
const contrast = (amount: number): Matrix => [0, 1, 2].map(row => [0, 1, 2, 3].map(column => column === 3 ? 0.5 - 0.5 * amount : row === column ? amount : 0));
const after = (second: Matrix, first: Matrix): Matrix => second.map(row => [0, 1, 2, 3].map(column => row[0] * first[0][column] + row[1] * first[1][column] + row[2] * first[2][column] + (column === 3 ? row[3] : 0)));
const LOOK_STEPS: Record<Look, Matrix[]> = {
  none: [], warm: [gains(1.08, 1.01, 0.9), contrast(1.05)], cool: [saturation(0.85), gains(0.92, 1, 1.1), contrast(1.05)], faded: [saturation(0.55), gains(1.04, 1, 0.92), contrast(0.8)],
  sepia: [[[0.393, 0.769, 0.189, 0], [0.349, 0.686, 0.168, 0], [0.272, 0.534, 0.131, 0]], contrast(0.92)], monochrome: [saturation(0), contrast(1.08)],
};

export function colorMatrix(effects: Effects): Matrix | null {
  const steps: Matrix[] = [], shift = effects.temperature / 100 * 0.2, lift = effects.brightness / 200;
  if (effects.temperature) steps.push(gains(1 + shift, 1, 1 - shift));
  if (effects.saturation) steps.push(saturation(1 + effects.saturation / 100));
  steps.push(...LOOK_STEPS[effects.look]);
  if (effects.contrast) steps.push(contrast(1 + effects.contrast / 100));
  if (effects.brightness) steps.push([[1, 0, 0, lift], [0, 1, 0, lift], [0, 0, 1, lift]]);
  return steps.length ? steps.reduce((result, step) => after(step, result), gains(1, 1, 1)) : null;
}

/** The matrix as an SVG feColorMatrix, which leaves transparency alone. */
export const svgMatrix = (matrix: Matrix) => [...matrix.map(row => [row[0], row[1], row[2], 0, row[3]]), [0, 0, 0, 1, 0]].flat().map(value => Number(value.toFixed(5))).join(" ");

// ── Placement and motion ────────────────────────────────────────────────────

const same = (a: Placement, b: Placement) => a.scale === b.scale && a.x === b.x && a.y === b.y;
export const isMoving = (effects: Effects) => effects.move_to !== null && !same(effects.move_to, effects.placement);
/** Whether a clip has any effect worth marking on the timeline. A transition style alone is not one. */
export const hasEffects = (effects: Effects) => isMoving(effects) || !same(effects.placement, STILL) || effects.opacity < 1 || colorMatrix(effects) !== null;

export function placementAt(effects: Effects, progress: number): Placement {
  const from = effects.placement, to = effects.move_to;
  if (!to) return from;
  const linear = Math.min(1, Math.max(0, progress)), p = effects.easing === "smooth" ? linear * linear * (3 - 2 * linear) : linear;
  return { scale: from.scale + (to.scale - from.scale) * p, x: from.x + (to.x - from.x) * p, y: from.y + (to.y - from.y) * p };
}

export const placementCss = ({ scale, x, y }: Placement) => scale === 1 && !x && !y ? undefined : `translate(${x}%, ${y}%) scale(${scale})`;

export const MOTIONS = { none: "None", zoom_in: "Slow zoom in", zoom_out: "Slow zoom out", pan_right: "Pan left to right", pan_left: "Pan right to left", tilt_down: "Pan top to bottom", tilt_up: "Pan bottom to top" } as const;
export type Motion = keyof typeof MOTIONS;
const PAN = 8, PAN_SCALE = 1.2; // An eighth of extra size on each side keeps the frame filled while panning.

export function motionEffects(motion: Motion): Pick<Effects, "placement" | "move_to"> {
  const at = (scale: number, x = 0, y = 0): Placement => ({ scale, x, y }), pan = (x: number, y: number) => ({ placement: at(PAN_SCALE, x, y), move_to: at(PAN_SCALE, -x || 0, -y || 0) });
  switch (motion) {
    case "none": return { placement: STILL, move_to: null };
    case "zoom_in": return { placement: at(1), move_to: at(1.2) };
    case "zoom_out": return { placement: at(1.2), move_to: at(1) };
    case "pan_right": return pan(PAN, 0);
    case "pan_left": return pan(-PAN, 0);
    case "tilt_down": return pan(0, PAN);
    case "tilt_up": return pan(0, -PAN);
  }
}

export function motionOf(effects: Effects): Motion | "custom" {
  if (!effects.move_to) return "none";
  return (Object.keys(MOTIONS) as Motion[]).find(name => { const { placement, move_to } = motionEffects(name); return move_to && same(placement, effects.placement) && same(move_to, effects.move_to!); }) ?? "custom";
}

/** How much of a dissolving clip shows, on average. The preview has no grain, so it uses this as its opacity. */
export const dissolveLevel = (progress: number) => Math.min(1, Math.max(0, progress * 1.25 - 0.125));

// ── Ducking ─────────────────────────────────────────────────────────────────

const DUCK_LEVEL = 0.25, DUCK_RAMP_MS = 350;
export type Span = [start: number, end: number];

export function mergeSpans(spans: Span[]): Span[] {
  const merged: Span[] = [];
  for (const [start, end] of [...spans].sort((a, b) => a[0] - b[0])) {
    const last = merged[merged.length - 1];
    if (last && start - last[1] < 2 * DUCK_RAMP_MS) last[1] = Math.max(last[1], end); else merged.push([start, end]);
  }
  return merged;
}

/** When narration is heard. Tracks set to duck are lowered during these times. */
export function speechSpans(content: TimelineContent, assets: AssetMap): Span[] {
  const audible = (clip: Clip) => !clip.muted && clip.volume > 0 && clip.asset_id !== null && Boolean(assets.get(clip.asset_id)?.has_audio);
  return mergeSpans(content.tracks.filter(track => !track.hidden && !track.muted && track.volume > 0 && track.kind !== "subtitle")
    .flatMap(track => track.clips.filter(clip => (clip.kind === "narration" || track.role === "narration") && audible(clip)).map(clip => [clip.start_ms, clip.start_ms + clip.duration_ms] as Span)));
}

export function duckLevel(time: number, spans: Span[]): number {
  let depth = 0;
  for (const [start, end] of spans) depth += Math.min(1, Math.max(0, Math.min((time - start) / DUCK_RAMP_MS + 1, (end - time) / DUCK_RAMP_MS + 1)));
  return 1 - (1 - DUCK_LEVEL) * depth;
}
