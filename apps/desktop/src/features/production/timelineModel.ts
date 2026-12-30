import type { Clip, Cue, MediaAsset, SourceMap, SourceScene, TimelineContent, Track, TrackKind, TrackRole } from "../../types/production";
import { dissolveLevel, NEUTRAL } from "./effects";

/** Pure timeline edits. Every function returns new content, never lets clips on a track overlap, and leaves locked tracks alone. */

export const MIN_CLIP_MS = 100;
export const MAX_TIMELINE_MS = 4 * 60 * 60 * 1000;
export const STILL_MS = 5000;
const JOIN_TOLERANCE_MS = 20;

export type AssetMap = Map<number, MediaAsset>;

export const newUid = () => `c-${crypto.randomUUID().replace(/-/g, "").slice(0, 24)}`;
export const clipEnd = (clip: Clip) => clip.start_ms + clip.duration_ms;
export const contentDuration = (content: TimelineContent) => Math.max(0, ...content.tracks.flatMap(track => track.clips.map(clipEnd)));
export const trackEnd = (track: Track) => Math.max(0, ...track.clips.map(clipEnd));

export function findClip(content: TimelineContent, uid: string | null) {
  for (const track of content.tracks) {
    const index = track.clips.findIndex(clip => clip.uid === uid);
    if (index >= 0) return { track, clip: track.clips[index], previous: track.clips[index - 1] as Clip | undefined, next: track.clips[index + 1] as Clip | undefined };
  }
  return null;
}

/** Clips that show a certain part of their source: media, and maps with a moving camera. */
const hasSource = (clip: Clip) => clip.kind === "asset" || clip.kind === "narration" || clip.kind === "geo_scene";

/** How much media a clip can show. Pictures, maps, and cards can be held for any length. */
export function mediaLimit(clip: Clip, assets: AssetMap): number {
  if (clip.kind !== "asset" && clip.kind !== "narration") return Infinity;
  return (clip.asset_id !== null ? assets.get(clip.asset_id)?.duration_ms : null) ?? Infinity;
}

export const isTouching = (previous: Clip | undefined, clip: Clip) => previous !== undefined && Math.abs(clipEnd(previous) - clip.start_ms) <= JOIN_TOLERANCE_MS;

export function makeClip(fields: Partial<Clip> & Pick<Clip, "kind" | "start_ms" | "duration_ms">): Clip {
  return {
    uid: newUid(), asset_id: null, storyboard_scene_id: null, geo_scene_id: null, narration_segment_id: null, label: "", text: "", source_in_ms: 0, volume: 1, muted: false,
    fade_in_ms: 0, fade_out_ms: 0, crossfade_ms: 0, fit: "contain", effects: NEUTRAL, text_style: null, ...fields,
  };
}

/** Keep transitions inside the clip after it gets shorter. */
export function fitTransitions(clip: Clip): Clip {
  const opening = clip.crossfade_ms || clip.fade_in_ms, total = opening + clip.fade_out_ms;
  if (total <= clip.duration_ms) return clip;
  const scale = clip.duration_ms / total;
  return { ...clip, crossfade_ms: Math.floor(clip.crossfade_ms * scale), fade_in_ms: Math.floor(clip.fade_in_ms * scale), fade_out_ms: Math.floor(clip.fade_out_ms * scale) };
}

export const sorted = (clips: Clip[]) => [...clips].sort((a, b) => a.start_ms - b.start_ms);

export function mapTrack(content: TimelineContent, uid: string, change: (track: Track) => Track): TimelineContent {
  return { ...content, tracks: content.tracks.map(track => track.uid === uid ? change(track) : track) };
}

/** The free position closest to the wanted one. */
export function freeStart(track: Track, wanted: number, duration: number, ignoreUid?: string): number {
  let best = Infinity, cursor = 0;
  const others = sorted(track.clips.filter(clip => clip.uid !== ignoreUid));
  for (const [start, end] of [...others.map(clip => [clip.start_ms, clipEnd(clip)]), [Infinity, Infinity]]) {
    if (start - cursor >= duration) {
      const candidate = Math.min(Math.max(wanted, cursor), start - duration);
      if (Math.abs(candidate - wanted) < Math.abs(best - wanted)) best = candidate;
    }
    cursor = Math.max(cursor, end);
  }
  return Math.round(best);
}

export function moveClip(content: TimelineContent, uid: string, wantedStart: number, targetTrackUid?: string): TimelineContent {
  const found = findClip(content, uid);
  if (!found || found.track.locked) return content;
  const target = content.tracks.find(track => track.uid === targetTrackUid && track.kind === found.track.kind && !track.locked) ?? found.track;
  const start = freeStart(target, Math.min(Math.max(0, wantedStart), MAX_TIMELINE_MS - found.clip.duration_ms), found.clip.duration_ms, uid);
  if (start + found.clip.duration_ms > MAX_TIMELINE_MS) return content;
  const moved = { ...found.clip, start_ms: start };
  return {
    ...content, tracks: content.tracks.map(track => {
      const clips = track.clips.filter(clip => clip.uid !== uid);
      return track.uid === target.uid ? { ...track, clips: sorted([...clips, moved]) } : clips.length === track.clips.length ? track : { ...track, clips };
    }),
  };
}

export function trimStart(content: TimelineContent, uid: string, wantedStart: number, assets: AssetMap): TimelineContent {
  const found = findClip(content, uid);
  if (!found || found.track.locked) return content;
  const { clip, previous, track } = found, playable = mediaLimit(clip, assets) !== Infinity;
  const lowest = Math.max(previous ? clipEnd(previous) : 0, playable ? clip.start_ms - clip.source_in_ms : 0);
  const start = Math.round(Math.min(Math.max(wantedStart, lowest), clipEnd(clip) - MIN_CLIP_MS)), delta = start - clip.start_ms;
  const next = fitTransitions({ ...clip, start_ms: start, duration_ms: clip.duration_ms - delta, source_in_ms: playable || hasSource(clip) ? Math.max(0, clip.source_in_ms + delta) : clip.source_in_ms });
  return mapTrack(content, track.uid, row => ({ ...row, clips: row.clips.map(item => item.uid === uid ? next : item) }));
}

export function trimEnd(content: TimelineContent, uid: string, wantedEnd: number, assets: AssetMap): TimelineContent {
  const found = findClip(content, uid);
  if (!found || found.track.locked) return content;
  const { clip, next, track } = found;
  const highest = Math.min(next ? next.start_ms : MAX_TIMELINE_MS, clip.start_ms + mediaLimit(clip, assets) - clip.source_in_ms);
  const end = Math.round(Math.max(Math.min(wantedEnd, highest), clip.start_ms + MIN_CLIP_MS));
  return mapTrack(content, track.uid, row => ({ ...row, clips: row.clips.map(item => item.uid === uid ? fitTransitions({ ...clip, duration_ms: end - clip.start_ms }) : item) }));
}

export function updateClip(content: TimelineContent, uid: string, change: Partial<Clip>): TimelineContent {
  return { ...content, tracks: content.tracks.map(track => !track.locked && track.clips.some(clip => clip.uid === uid) ? { ...track, clips: track.clips.map(clip => clip.uid === uid ? fitTransitions({ ...clip, ...change }) : clip) } : track) };
}

export function removeClip(content: TimelineContent, uid: string): TimelineContent {
  return { ...content, tracks: content.tracks.map(track => !track.locked && track.clips.some(clip => clip.uid === uid) ? { ...track, clips: track.clips.filter(clip => clip.uid !== uid) } : track) };
}

/** Place new clips one after another, starting in free space at or after the wanted time. */
export function insertClips(content: TimelineContent, trackUid: string, clips: Clip[], at: number): TimelineContent {
  return mapTrack(content, trackUid, track => {
    if (track.locked) return track;
    let next = track, cursor = at;
    for (const clip of clips) {
      while (true) {
        const blocking = next.clips.find(item => item.start_ms < cursor + clip.duration_ms && clipEnd(item) > cursor);
        if (!blocking) break;
        cursor = clipEnd(blocking);
      }
      if (cursor + clip.duration_ms > MAX_TIMELINE_MS) break;
      next = { ...next, clips: sorted([...next.clips, { ...clip, start_ms: cursor }]) };
      cursor += clip.duration_ms;
    }
    return next;
  });
}

export function addTrack(content: TimelineContent, kind: TrackKind, options: { role?: TrackRole; name?: string } = {}): TimelineContent {
  const role = options.role ?? "standard", count = content.tracks.filter(track => track.kind === kind && track.role === role).length + 1;
  const name = options.name ?? `${role === "music" ? "Music" : role === "narration" ? "Narration" : { visual: "Video", audio: "Audio", subtitle: "Subtitles" }[kind]} ${count}`;
  return { ...content, tracks: [...content.tracks, { uid: newUid(), kind, name, hidden: false, muted: false, locked: false, volume: 1, role, duck: role === "music", clips: [] }] };
}

export function updateTrack(content: TimelineContent, uid: string, change: Partial<Omit<Track, "uid" | "kind" | "clips">>): TimelineContent {
  return mapTrack(content, uid, track => ({ ...track, ...change }));
}

export const removeTrack = (content: TimelineContent, uid: string): TimelineContent => ({ ...content, tracks: content.tracks.filter(track => track.uid !== uid || track.locked) });

/** Use the preferred track if it suits, else the first of that kind, else a new one. With a role, tracks meant for something else are passed over. */
export function trackFor(content: TimelineContent, kind: TrackKind, preferredUid?: string | null, role?: TrackRole): [TimelineContent, string] {
  const matching = content.tracks.filter(track => track.kind === kind && !track.locked);
  const track = role ? matching.find(item => item.role === role) ?? matching.find(item => item.role === "standard") : matching.find(item => item.uid === preferredUid) ?? matching[0];
  if (track) return [content, track.uid];
  const next = addTrack(content, kind, { role });
  return [next, next.tracks[next.tracks.length - 1].uid];
}

export function assetClip(asset: MediaAsset): Clip {
  return makeClip({ kind: "asset", asset_id: asset.id, label: asset.name, start_ms: 0, duration_ms: Math.max(MIN_CLIP_MS, asset.duration_ms ?? STILL_MS) });
}

export function sceneClip(scene: SourceScene): Clip {
  return makeClip({ kind: "storyboard_scene", storyboard_scene_id: scene.id, label: scene.title, start_ms: 0, duration_ms: Math.max(1, scene.duration_seconds) * 1000 });
}

export function mapClip(map: SourceMap): Clip {
  return makeClip({ kind: "geo_scene", geo_scene_id: map.id, label: map.name, start_ms: 0, duration_ms: map.camera_ms || STILL_MS });
}

/** Scenes in storyboard order. Their narration, if wanted, starts with the scene it belongs to. */
export function insertScenes(content: TimelineContent, scenes: SourceScene[], options: { visualTrack?: string | null; narration: boolean }): TimelineContent {
  let [next, visual] = trackFor(content, "visual", options.visualTrack);
  const clips = scenes.map(sceneClip);
  next = insertClips(next, visual, clips, trackEnd(next.tracks.find(track => track.uid === visual)!));
  if (!options.narration) return next;
  let audio: string;
  [next, audio] = trackFor(next, "audio", null, "narration");
  scenes.forEach((scene, index) => {
    const placed = findClip(next, clips[index].uid);
    if (placed) next = insertClips(next, audio, scene.narration.map(item => narrationClip(scene, item)), placed.clip.start_ms);
  });
  return next;
}

export function narrationClip(scene: SourceScene, segment: SourceScene["narration"][number]): Clip {
  return makeClip({ kind: "narration", narration_segment_id: segment.id, label: `Narration · ${scene.title}`.slice(0, 300), text: segment.text, start_ms: 0, duration_ms: Math.max(1000, Math.round(segment.estimated_duration_seconds * 1000)) });
}

/** Give a recording to its narration clip, or put it at the end of the narration track. */
export function placeNarration(content: TimelineContent, asset: MediaAsset, segmentId: number | null, label: string): TimelineContent {
  const length = Math.max(MIN_CLIP_MS, asset.duration_ms ?? STILL_MS);
  for (const track of content.tracks) {
    const index = segmentId === null || track.locked ? -1 : track.clips.findIndex(clip => clip.narration_segment_id === segmentId);
    if (index < 0) continue;
    const room = (track.clips[index + 1]?.start_ms ?? MAX_TIMELINE_MS) - track.clips[index].start_ms;
    return updateClip(content, track.clips[index].uid, { asset_id: asset.id, source_in_ms: 0, duration_ms: Math.min(length, room) });
  }
  const [next, uid] = trackFor(content, "audio", null, "narration");
  return insertClips(next, uid, [{ ...assetClip(asset), label: label.slice(0, 300) }], trackEnd(next.tracks.find(track => track.uid === uid)!));
}

/** Put imported cues on their own timing, skipping any that collide with existing subtitles. */
export function insertCues(content: TimelineContent, cues: Cue[], trackUid?: string | null): { content: TimelineContent; added: number } {
  const [base, uid] = trackFor(content, "subtitle", trackUid), track = base.tracks.find(item => item.uid === uid)!;
  const fresh = cues.filter(cue => !track.clips.some(clip => clip.start_ms < cue.end_ms && clipEnd(clip) > cue.start_ms))
    .map(cue => makeClip({ kind: "subtitle", start_ms: cue.start_ms, duration_ms: cue.end_ms - cue.start_ms, text: cue.text }));
  return { content: mapTrack(base, uid, item => ({ ...item, clips: sorted([...item.clips, ...fresh]) })), added: fresh.length };
}

/** Pull a time onto a nearby clip edge, chapter, or marker, and otherwise onto the grid if there is one. */
export function snap(content: TimelineContent, time: number, tolerance: number, extra: number[] = [], ignoreUid?: string, grid = 0): number {
  let best = time, distance = tolerance;
  for (const edge of [0, ...extra, ...content.chapters.map(chapter => chapter.start_ms), ...content.tracks.flatMap(track => track.clips.filter(clip => clip.uid !== ignoreUid).flatMap(clip => [clip.start_ms, clipEnd(clip)]))]) {
    if (Math.abs(edge - time) < distance) { best = edge; distance = Math.abs(edge - time); }
  }
  if (grid && best === time) { const line = Math.round(time / grid) * grid; if (Math.abs(line - time) < tolerance) return line; }
  return best;
}

/** Where a dragged clip lands: on whichever of its edges is near something, else on the grid. */
export function snapMove(content: TimelineContent, clip: Pick<Clip, "uid" | "duration_ms">, wanted: number, tolerance: number, extra: number[] = [], grid = 0): number {
  const start = snap(content, wanted, tolerance, extra, clip.uid);
  if (start !== wanted) return start;
  const end = snap(content, wanted + clip.duration_ms, tolerance, extra, clip.uid) - clip.duration_ms;
  return end !== wanted && end >= 0 ? end : snap(content, wanted, tolerance, extra, clip.uid, grid);
}

/** What shows at a moment, bottom layer first. A clip stays beneath the crossfade that follows it. */
export function visibleAt(content: TimelineContent, time: number, lookahead = 0): { clip: Clip; track: Track; opacity: number; next?: Clip }[] {
  const layers: { clip: Clip; track: Track; opacity: number; next?: Clip }[] = [];
  for (const track of content.tracks) {
    if (track.kind !== "visual" || track.hidden) continue;
    track.clips.forEach((clip, index) => {
      const next = track.clips[index + 1] as Clip | undefined, tail = next && isTouching(clip, next) ? next.crossfade_ms : 0;
      if (time < clip.start_ms - lookahead || time >= clipEnd(clip) + tail) return;
      layers.push({ clip, track, next, opacity: time < clip.start_ms ? 0 : pictureLevel(clip, time) });
    });
  }
  return layers;
}

/** A dissolve reveals grains rather than fading evenly; this is how much of the picture they show together. */
export function pictureLevel(clip: Clip, time: number): number {
  if (!clip.crossfade_ms || clip.effects.transition !== "dissolve") return fadeLevel(clip, time);
  return dissolveLevel((time - clip.start_ms) / clip.crossfade_ms) * fadeLevel({ ...clip, crossfade_ms: 0 }, time);
}

export function fadeLevel(clip: Clip, time: number): number {
  const local = time - clip.start_ms, opening = clip.fade_in_ms || clip.crossfade_ms;
  const up = opening && local < opening ? local / opening : 1;
  const down = clip.fade_out_ms && local > clip.duration_ms - clip.fade_out_ms ? Math.max(0, (clip.duration_ms - local) / clip.fade_out_ms) : 1;
  return Math.max(0, Math.min(up, down));
}
