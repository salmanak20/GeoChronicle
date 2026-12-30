import type { Camera, CameraKeyframe, Easing } from "../../types/geo";

/**
 * Where an animated map looks at any moment. The exported video uses the same formulas in
 * `services/backend/app/services/camera.py`; `packages/contracts/map-camera.json` holds values both must give.
 */

/** Mercator position from 0 to 1, zoom, and bearing in degrees. */
export type View = { x: number; y: number; zoom: number; bearing: number };

export const REFERENCE = 800;
export const TILE = 256;
export const MAX_CAMERA_MS = 10 * 60 * 1000;
export const MIN_KEYFRAME_GAP_MS = 100;
const CURVE = 1.42;
const MAX_LATITUDE = 85.0511;
const wrap = (value: number, size: number) => ((value % size) + size) % size;

export function unit(lon: number, lat: number): [number, number] {
  const angle = Math.max(-MAX_LATITUDE, Math.min(MAX_LATITUDE, lat)) * Math.PI / 180;
  return [(lon + 180) / 360, (1 - Math.log(Math.tan(angle) + 1 / Math.cos(angle)) / Math.PI) / 2];
}

export function viewOf(frame: Pick<CameraKeyframe, "lat" | "lon" | "zoom" | "bearing">): View {
  const [x, y] = unit(frame.lon, frame.lat);
  return { x, y, zoom: frame.zoom, bearing: frame.bearing ?? 0 };
}

export function ease(kind: Easing, t: number): number {
  return kind === "smooth" ? t * t * (3 - 2 * t) : kind === "ease_in" ? t * t : kind === "ease_out" ? t * (2 - t) : t;
}

/** Share of the way travelled, and the zoom. Zooming keeps one point of the map still on screen. */
function direct(start: number, target: number, t: number): [number, number] {
  const zoom = start + (target - start) * t;
  if (Math.abs(target - start) < 1e-6) return [t, zoom];
  const first = 2 ** -start, last = 2 ** -target;
  return [(first - 2 ** -zoom) / (first - last), zoom];
}

/** Pull back, travel, and approach, after van Wijk and Nuij, "Smooth and efficient zooming and panning". */
function flight(start: number, target: number, distance: number, t: number): [number, number] {
  const w0 = REFERENCE * 2 ** -start, w1 = REFERENCE * 2 ** -target, u1 = distance * TILE, square = CURVE * CURVE;
  if (u1 < 1e-6 * Math.max(w0, w1)) return [t, start + (target - start) * t];
  const r = (w: number, sign: number) => -Math.asinh((w1 * w1 - w0 * w0 + sign * square * square * u1 * u1) / (2 * w * square * u1));
  const r0 = r(w0, 1), r1 = r(w1, -1), s = t * (r1 - r0) / CURVE;
  const u = w0 * (Math.cosh(r0) * Math.tanh(CURVE * s + r0) - Math.sinh(r0)) / square, w = w0 * Math.cosh(r0) / Math.cosh(CURVE * s + r0);
  return [u / u1, Math.log2(REFERENCE / w)];
}

export function between(start: View, end: View, path: CameraKeyframe["path"], t: number): View {
  if (t <= 0) return start;
  if (t >= 1) return end;
  // The short way around the globe and around the compass.
  const dx = wrap(end.x - start.x + 0.5, 1) - 0.5, dy = end.y - start.y, turn = wrap(end.bearing - start.bearing + 180, 360) - 180;
  const [share, zoom] = path === "fly" ? flight(start.zoom, end.zoom, Math.hypot(dx, dy), t) : direct(start.zoom, end.zoom, t);
  return { x: start.x + dx * share, y: start.y + dy * share, zoom, bearing: start.bearing + turn * t };
}

/** The camera at a moment. Before the first and after the last keyframe it stands still. */
export function viewAt(keyframes: CameraKeyframe[], ms: number): View {
  if (ms <= keyframes[0].time_ms) return viewOf(keyframes[0]);
  for (let index = 1; index < keyframes.length; index++) {
    const start = keyframes[index - 1], end = keyframes[index];
    if (ms < end.time_ms) return between(viewOf(start), viewOf(end), end.path ?? "direct", ease(end.easing ?? "smooth", (ms - start.time_ms) / (end.time_ms - start.time_ms)));
  }
  return viewOf(keyframes[keyframes.length - 1]);
}

export const cameraDuration = (camera: Camera | null | undefined) => camera?.keyframes.length ? camera.keyframes[camera.keyframes.length - 1].time_ms : 0;

/** Where a point of the map appears in a picture of this size. */
export function project(view: View, width: number, height: number, [x, y]: [number, number]): [number, number] {
  const world = worldSize(view, width, height), across = (x - view.x) * world, down = (y - view.y) * world, turn = wrap(view.bearing, 360) * Math.PI / 180;
  return [width / 2 + across * Math.cos(turn) + down * Math.sin(turn), height / 2 - across * Math.sin(turn) + down * Math.cos(turn)];
}

export const worldSize = (view: View, width: number, height: number) => TILE * 2 ** view.zoom * Math.max(width, height) / REFERENCE;

// ── Editing ─────────────────────────────────────────────────────────────────

const inOrder = (frames: CameraKeyframe[]) => [...frames].sort((a, b) => a.time_ms - b.time_ms);
/** The first keyframe is always at the start. */
const fromZero = (frames: CameraKeyframe[]) => frames.map(frame => ({ ...frame, time_ms: frame.time_ms - frames[0].time_ms }));

export function addKeyframe(frames: CameraKeyframe[], place: Pick<CameraKeyframe, "lat" | "lon" | "zoom" | "bearing">, gap = 3000): CameraKeyframe[] {
  const last = frames[frames.length - 1];
  return [...frames, { ...place, time_ms: last ? Math.min(MAX_CAMERA_MS, last.time_ms + gap) : 0, easing: "smooth", path: "direct" }];
}

export const removeKeyframe = (frames: CameraKeyframe[], index: number): CameraKeyframe[] => { const rest = frames.filter((_, at) => at !== index); return rest.length ? fromZero(rest) : rest; };

export const changeKeyframe = (frames: CameraKeyframe[], index: number, change: Partial<CameraKeyframe>): CameraKeyframe[] => fromZero(inOrder(frames.map((frame, at) => at === index ? { ...frame, ...change } : frame)));

/** Play the same move faster or slower. */
export function stretch(frames: CameraKeyframe[], duration: number): CameraKeyframe[] {
  const current = frames.length ? frames[frames.length - 1].time_ms : 0;
  return current ? frames.map(frame => ({ ...frame, time_ms: Math.round(frame.time_ms * duration / current) })) : frames;
}

/** Explains what keeps these keyframes from being saved, or returns null. */
export function keyframeProblem(frames: CameraKeyframe[]): string | null {
  if (frames.some(frame => !(Math.abs(frame.lat) <= 85) || !(Math.abs(frame.lon) <= 180) || !(frame.zoom >= 0 && frame.zoom <= 18) || !(Math.abs(frame.bearing) <= 360))) return "Latitude goes from -85 to 85, longitude from -180 to 180, zoom from 0 to 18, and rotation from -360 to 360.";
  if (frames.some((frame, index) => index > 0 && frame.time_ms - frames[index - 1].time_ms < MIN_KEYFRAME_GAP_MS)) return "Keyframes must be at least 0.1 seconds apart.";
  return cameraDuration({ keyframes: frames }) > MAX_CAMERA_MS ? "A camera move can last up to 10 minutes." : null;
}
