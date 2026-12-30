import type { Chapter, Clip, Effects, SourceMap, TextPreset, TimelineContent, TimelineDefaults, Track } from "../../types/production";
import { motionEffects, NEUTRAL, placementAt } from "./effects";
import { textClip } from "./titles";
import { addTrack, clipEnd, findClip, freeStart, insertClips, isTouching, makeClip, mapClip, mapTrack, mediaLimit, MIN_CLIP_MS, newUid, sorted, trackEnd, trackFor, updateClip, type AssetMap } from "./timelineModel";

/** Editing operations built on the basic timeline model. Like it, they are pure and respect locked tracks. */

const changed = (content: TimelineContent, track: Track, clips: Clip[]) => mapTrack(content, track.uid, row => ({ ...row, clips: repairCrossfades(sorted(clips)) }));

/** A crossfade needs a clip directly before it that is long enough. Reordering and closing gaps can break that. */
function repairCrossfades(clips: Clip[]): Clip[] {
  return clips.map((clip, index) => {
    if (!clip.crossfade_ms) return clip;
    const previous = clips[index - 1], longest = previous && isTouching(previous, clip) ? previous.duration_ms : 0;
    return clip.crossfade_ms <= longest ? clip : { ...clip, crossfade_ms: longest };
  });
}

// ── Clips ───────────────────────────────────────────────────────────────────

export const canSplit = (clip: Clip, time: number) => time - clip.start_ms >= MIN_CLIP_MS && clipEnd(clip) - time >= MIN_CLIP_MS;

/** Cut a clip in two at a time. Returns the uid of the second part. */
export function splitClip(content: TimelineContent, uid: string, time: number, assets: AssetMap): { content: TimelineContent; uid: string } {
  const found = findClip(content, uid), at = Math.round(time);
  if (!found || found.track.locked || !canSplit(found.clip, at)) return { content, uid };
  const { clip, track, next } = found, length = at - clip.start_ms, playable = mediaLimit(clip, assets) !== Infinity;
  const middle = placementAt(clip.effects, length / clip.duration_ms), moving = clip.effects.move_to !== null;
  const first: Clip = { ...clip, duration_ms: length, fade_out_ms: 0, crossfade_ms: Math.min(clip.crossfade_ms, length), fade_in_ms: Math.min(clip.fade_in_ms, length), effects: moving ? { ...clip.effects, move_to: middle } : clip.effects };
  const second: Clip = {
    ...clip, uid: newUid(), start_ms: at, duration_ms: clip.duration_ms - length, source_in_ms: playable || clip.kind === "geo_scene" ? clip.source_in_ms + length : clip.source_in_ms, fade_in_ms: 0, crossfade_ms: 0,
    fade_out_ms: Math.min(clip.fade_out_ms, clip.duration_ms - length), effects: moving ? { ...clip.effects, placement: middle } : clip.effects,
  };
  const rest = track.clips.filter(item => item.uid !== uid && item.uid !== next?.uid);
  return { content: changed(content, track, [...rest, first, second, ...(next ? [next] : [])]), uid: second.uid };
}

/** Copy a clip into the first free space after it. */
export function duplicateClip(content: TimelineContent, uid: string): { content: TimelineContent; uid: string } {
  const found = findClip(content, uid);
  if (!found || found.track.locked) return { content, uid };
  const copy = { ...found.clip, uid: newUid(), crossfade_ms: 0 }, next = insertClips(content, found.track.uid, [copy], clipEnd(found.clip));
  return findClip(next, copy.uid) ? { content: next, uid: copy.uid } : { content, uid };
}

const pull = (content: TimelineContent, track: Track, clips: Clip[], from: number, distance: number) => changed(content, track, clips.map(clip => clip.start_ms >= from ? { ...clip, start_ms: clip.start_ms - distance } : clip));

/** Remove a clip and move everything after it on the same track forward by its length. */
export function rippleRemove(content: TimelineContent, uid: string): TimelineContent {
  const found = findClip(content, uid);
  if (!found || found.track.locked) return content;
  return pull(content, found.track, found.track.clips.filter(clip => clip.uid !== uid), found.clip.start_ms, found.clip.duration_ms);
}

export function gapBefore(content: TimelineContent, uid: string): number {
  const found = findClip(content, uid);
  return found ? found.clip.start_ms - (found.previous ? clipEnd(found.previous) : 0) : 0;
}

export function closeGap(content: TimelineContent, uid: string): TimelineContent {
  const found = findClip(content, uid), gap = gapBefore(content, uid);
  return !found || found.track.locked || !gap ? content : pull(content, found.track, found.track.clips, found.clip.start_ms, gap);
}

/** Swap a clip with its neighbour. Together they keep the space they had. */
export function reorderClip(content: TimelineContent, uid: string, direction: -1 | 1): TimelineContent {
  const found = findClip(content, uid), other = direction < 0 ? found?.previous : found?.next;
  if (!found || !other || found.track.locked) return content;
  const [left, right] = direction < 0 ? [other, found.clip] : [found.clip, other], end = clipEnd(right);
  return changed(content, found.track, found.track.clips.map(clip => clip.uid === right.uid ? { ...clip, start_ms: left.start_ms } : clip.uid === left.uid ? { ...clip, start_ms: end - left.duration_ms } : clip));
}

/** A free place at exactly this time, on a suitable track or a new one. */
function roomFor(content: TimelineContent, suits: (track: Track) => boolean, create: (content: TimelineContent) => TimelineContent, start: number, duration: number): [TimelineContent, string] {
  const track = content.tracks.find(item => suits(item) && !item.locked && freeStart(item, start, duration) === start);
  if (track) return [content, track.uid];
  const next = create(content);
  return [next, next.tracks[next.tracks.length - 1].uid];
}

/** Put a video's sound on an audio track of its own, in sync, and silence the original. */
export function detachAudio(content: TimelineContent, uid: string, assets: AssetMap): { content: TimelineContent; uid: string } {
  const found = findClip(content, uid), asset = found?.clip.asset_id ? assets.get(found.clip.asset_id) : undefined;
  if (!found || found.track.locked || found.track.kind !== "visual" || found.clip.kind !== "asset" || !asset?.has_audio) return { content, uid };
  const { clip } = found, sound = makeClip({ kind: "asset", asset_id: clip.asset_id, label: clip.label, start_ms: clip.start_ms, duration_ms: clip.duration_ms, source_in_ms: clip.source_in_ms, volume: clip.volume, fade_in_ms: clip.fade_in_ms || clip.crossfade_ms, fade_out_ms: clip.fade_out_ms });
  const [next, track] = roomFor(updateClip(content, uid, { muted: true }), item => item.kind === "audio" && item.role === "standard", value => addTrack(value, "audio"), clip.start_ms, clip.duration_ms);
  return { content: insertClips(next, track, [sound], clip.start_ms), uid: sound.uid };
}

// ── Titles and maps ─────────────────────────────────────────────────────────

/** Titles go on a picture track above the first one, so that they cover what is below. */
export function addText(content: TimelineContent, preset: TextPreset, at: number, text?: string, change: Partial<Clip> = {}): { content: TimelineContent; uid: string } {
  const clip = { ...textClip(preset, text), ...change }, start = Math.max(0, Math.round(at)), base = content.tracks.find(track => track.kind === "visual")?.uid;
  const taken = content.tracks.filter(track => /^Titles( \d+)?$/.test(track.name)).length, name = taken ? `Titles ${taken + 1}` : "Titles";
  const [next, track] = roomFor(content, item => item.kind === "visual" && item.uid !== base, value => addTrack(value.tracks.some(item => item.kind === "visual") ? value : addTrack(value, "visual"), "visual", { name }), start, clip.duration_ms);
  return { content: insertClips(next, track, [clip], start), uid: clip.uid };
}

const MAP_MS = 6000, MAP_FADE_MS = 1000;

/** Maps one after another, each dissolving into the next with a slow zoom, and labelled if wanted. */
export function insertMapSequence(content: TimelineContent, maps: SourceMap[], options: { visualTrack?: string | null; transition: Effects["transition"]; labels: boolean }): TimelineContent {
  let [next, track] = trackFor(content, "visual", options.visualTrack);
  // A map with its own camera move plays that; the others get a slow zoom.
  const clips = maps.map((map, index): Clip => ({ ...mapClip(map), duration_ms: map.camera_ms || MAP_MS, effects: { ...NEUTRAL, ...(map.camera_ms ? {} : motionEffects(index % 2 ? "zoom_out" : "zoom_in")), transition: options.transition } }));
  next = insertClips(next, track, clips, trackEnd(next.tracks.find(item => item.uid === track)!));
  const placed = new Set(clips.map(clip => clip.uid));
  next = mapTrack(next, track, row => ({ ...row, clips: row.clips.map((clip, index) => placed.has(clip.uid) && isTouching(row.clips[index - 1], clip) && !row.clips[index - 1].fade_out_ms ? { ...clip, crossfade_ms: Math.min(MAP_FADE_MS, row.clips[index - 1].duration_ms) } : clip) }));
  if (options.labels) for (const { uid } of clips) { const clip = findClip(next, uid)?.clip; if (clip) next = addText(next, "location", clip.start_ms + MAP_FADE_MS, clip.label).content; }
  return next;
}

// ── Template defaults ───────────────────────────────────────────────────────

/** Give new pictures the length and look that the timeline's template sets. */
export function withDefaults(clips: Clip[], defaults: TimelineDefaults | null, assets: AssetMap): Clip[] {
  if (!defaults) return clips;
  return clips.map(clip => {
    if (clip.kind === "text") return { ...clip, text_style: defaults.text_styles[clip.text_style!.preset] ?? clip.text_style };
    const still = clip.kind === "asset" && assets.get(clip.asset_id!)?.kind === "image";
    return { ...clip, effects: defaults.look, duration_ms: still ? defaults.picture_ms : clip.duration_ms };
  });
}

/** Blend new clips into the ones directly before them, as the template sets. */
export function joinWithDefaults(content: TimelineContent, uids: string[], defaults: TimelineDefaults | null): TimelineContent {
  if (!defaults || defaults.transition === "none") return content;
  const transition = defaults.transition;
  return uids.reduce((next, uid) => {
    const found = findClip(next, uid), previous = found?.previous;
    if (!found || !previous || !isTouching(previous, found.clip) || previous.fade_out_ms || previous.kind === "text") return next;
    const crossfade_ms = Math.min(defaults.transition_ms, Math.floor(previous.duration_ms / 2), Math.floor(found.clip.duration_ms / 2));
    return updateClip(next, uid, { crossfade_ms, effects: { ...found.clip.effects, transition } });
  }, content);
}

// ── Tracks ──────────────────────────────────────────────────────────────────

/** Move a track among those of its kind. For pictures, a higher track covers the lower ones. */
export function moveTrack(content: TimelineContent, uid: string, direction: "up" | "down"): TimelineContent {
  const track = content.tracks.find(item => item.uid === uid);
  if (!track) return content;
  // Picture tracks are listed top layer first, which is the reverse of how they are stored.
  const step = (direction === "up") === (track.kind === "visual") ? 1 : -1, peers = content.tracks.filter(item => item.kind === track.kind), other = peers[peers.indexOf(track) + step];
  return other ? { ...content, tracks: content.tracks.map(item => item === track ? other : item === other ? track : item) } : content;
}

/** Give every picture on unlocked tracks the same color settings. */
export function applyColorToAll(content: TimelineContent, { brightness, contrast, saturation, temperature, look }: Effects): TimelineContent {
  return { ...content, tracks: content.tracks.map(track => track.kind !== "visual" || track.locked ? track : { ...track, clips: track.clips.map(clip => clip.kind === "text" ? clip : { ...clip, effects: { ...clip.effects, brightness, contrast, saturation, temperature, look } }) }) };
}

// ── Chapters ────────────────────────────────────────────────────────────────

const inOrder = (chapters: Chapter[]) => [...chapters].sort((a, b) => a.start_ms - b.start_ms);

export function addChapter(content: TimelineContent, at: number, title = `Chapter ${content.chapters.length + 1}`): { content: TimelineContent; uid: string } {
  const start_ms = Math.max(0, Math.round(at)), existing = content.chapters.find(chapter => Math.abs(chapter.start_ms - start_ms) < MIN_CLIP_MS);
  if (existing) return { content, uid: existing.uid };
  const chapter = { uid: newUid(), title: title.trim().slice(0, 200) || "Chapter", start_ms };
  return { content: { ...content, chapters: inOrder([...content.chapters, chapter]) }, uid: chapter.uid };
}

export const updateChapter = (content: TimelineContent, uid: string, change: Partial<Omit<Chapter, "uid">>): TimelineContent => ({ ...content, chapters: inOrder(content.chapters.map(chapter => chapter.uid === uid ? { ...chapter, ...change } : chapter)) });
export const removeChapter = (content: TimelineContent, uid: string): TimelineContent => ({ ...content, chapters: content.chapters.filter(chapter => chapter.uid !== uid) });

/** One chapter per storyboard scene or section heading on the timeline. Existing chapters are kept. */
export function chaptersFromTimeline(content: TimelineContent): TimelineContent {
  const marks = content.tracks.flatMap(track => track.kind === "visual" && !track.hidden ? track.clips.filter(clip => clip.kind === "storyboard_scene" || clip.text_style?.preset === "heading") : []);
  return marks.sort((a, b) => a.start_ms - b.start_ms).reduce((next, clip) => addChapter(next, clip.start_ms, clip.kind === "text" ? clip.text.trim().split("\n")[0] : clip.label).content, content);
}

// ── Navigation ──────────────────────────────────────────────────────────────

/** The nearest clip edge or chapter before or after a time. */
export function editPoint(content: TimelineContent, time: number, direction: -1 | 1): number | null {
  const points = [0, ...content.chapters.map(chapter => chapter.start_ms), ...content.tracks.flatMap(track => track.clips.flatMap(clip => [clip.start_ms, clipEnd(clip)]))];
  const ahead = points.filter(point => (point - time) * direction > 1);
  return ahead.length ? ahead.reduce((best, point) => Math.abs(point - time) < Math.abs(best - time) ? point : best) : null;
}

/** The start of the frame a number of steps away from the one being shown. */
export const stepFrame = (time: number, fps: number, frames: number) => Math.max(0, (Math.floor(time * fps / 1000 + 0.001) + frames) * 1000 / fps);
