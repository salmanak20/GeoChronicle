import { describe, expect, it } from "vitest";
import type { Clip, MediaAsset, SourceScene, TimelineContent } from "../../types/production";
import { formatTime } from "./productionApi";
import { addTrack, assetClip, clipEnd, contentDuration, fadeLevel, findClip, freeStart, insertClips, insertCues, insertScenes, isTouching, makeClip, moveClip, removeClip, removeTrack, snap, trackFor, trimEnd, trimStart, updateClip, visibleAt } from "./timelineModel";

const video = { id: 1, kind: "video", name: "v.mp4", duration_ms: 10_000, has_audio: true } as MediaAsset;
const assets = new Map([[1, video]]);
const clip = (uid: string, start_ms: number, duration_ms: number, more: Partial<Clip> = {}) => makeClip({ kind: "geo_scene", geo_scene_id: 1, uid, start_ms, duration_ms, ...more });
const content = (...clips: Clip[]): TimelineContent => ({
  name: "T", chapters: [], subtitle_style: { font_size: 48, color: "#ffffff", background: "outline", background_color: "#000000", position: "bottom" }, export_settings: { resolution: "720p", fps: 30, quality: "standard" },
  tracks: [{ uid: "v1", kind: "visual", name: "Video 1", hidden: false, muted: false, locked: false, volume: 1, role: "standard", duck: false, clips }, { uid: "v2", kind: "visual", name: "Video 2", hidden: false, muted: false, locked: false, volume: 1, role: "standard", duck: false, clips: [] }, { uid: "a1", kind: "audio", name: "Audio 1", hidden: false, muted: false, locked: false, volume: 1, role: "standard", duck: false, clips: [] }],
});
const at = (value: TimelineContent, uid: string) => findClip(value, uid)!.clip;
const noOverlap = (value: TimelineContent) => value.tracks.every(track => track.clips.every((item, index) => index === 0 || clipEnd(track.clips[index - 1]) <= item.start_ms));

describe("moving", () => {
  const base = content(clip("one", 0, 2000), clip("two", 2000, 2000), clip("three", 6000, 1000));
  it("uses the nearest free gap instead of overlapping", () => {
    expect(at(moveClip(base, "three", 4200), "three").start_ms).toBe(4200);
    expect(at(moveClip(base, "three", 3500), "three").start_ms).toBe(4000);
    expect(at(moveClip(base, "one", 5500), "one").start_ms).toBe(4000);
    expect(noOverlap(moveClip(base, "one", 5500))).toBe(true);
  });
  it("never starts before zero and keeps clips in order", () => {
    const moved = moveClip(base, "one", 9000);
    expect(moved.tracks[0].clips.map(item => item.uid)).toEqual(["two", "three", "one"]);
    expect(at(moveClip(base, "one", -500), "one").start_ms).toBe(0);
  });
  it("changes track only for the same kind", () => {
    expect(findClip(moveClip(base, "one", 500, "v2"), "one")!.track.uid).toBe("v2");
    expect(findClip(moveClip(base, "one", 0, "a1"), "one")!.track.uid).toBe("v1");
  });
  it("leaves the original content unchanged", () => { const before = JSON.stringify(base); moveClip(base, "one", 9000); trimEnd(base, "two", 5000, assets); removeClip(base, "one"); expect(JSON.stringify(base)).toBe(before); });
  it("finds no room between tight clips", () => expect(freeStart(base.tracks[0], 2500, 3000)).toBe(7000));
});

describe("trimming", () => {
  const media = content(clip("a", 0, 1000), { ...assetClip(video), uid: "m", start_ms: 3000, duration_ms: 4000, source_in_ms: 1000 }, clip("b", 9000, 1000));
  it("moves the source position with the start, limited by the source", () => {
    expect(at(trimStart(media, "m", 4000, assets), "m")).toMatchObject({ start_ms: 4000, duration_ms: 3000, source_in_ms: 2000 });
    expect(at(trimStart(media, "m", 0, assets), "m")).toMatchObject({ start_ms: 2000, duration_ms: 5000, source_in_ms: 0 });
  });
  it("stops the end at the source length and at the next clip", () => {
    expect(clipEnd(at(trimEnd(media, "m", 20_000, assets), "m"))).toBe(9000);
    expect(at(trimEnd(removeClip(media, "b"), "m", 20_000, assets), "m").duration_ms).toBe(9000);
  });
  it("keeps the smallest length and lets stills grow", () => {
    expect(at(trimEnd(media, "m", 0, assets), "m").duration_ms).toBe(100);
    expect(at(trimStart(media, "m", 99_000, assets), "m").duration_ms).toBe(100);
    expect(at(trimEnd(media, "b", 60_000, assets), "b").duration_ms).toBe(51_000);
  });
  it("shrinks transitions to fit", () => {
    const next = at(trimEnd(content(clip("a", 0, 4000, { fade_in_ms: 1000, fade_out_ms: 1000 })), "a", 1000, assets), "a");
    expect(next.fade_in_ms + next.fade_out_ms).toBeLessThanOrEqual(1000);
    expect(next.fade_in_ms).toBe(500);
  });
});

describe("adding", () => {
  it("queues clips after whatever is in the way", () => {
    const next = insertClips(content(clip("a", 1000, 2000)), "v1", [clip("x", 0, 500), clip("y", 0, 1000)], 500);
    expect(at(next, "x").start_ms).toBe(500);
    expect(at(next, "y").start_ms).toBe(3000);
    expect(noOverlap(next)).toBe(true);
  });
  const scene = (id: number, seconds: number, narration = 0): SourceScene => ({ id, scene_number: id, title: `Scene ${id}`, description: "", duration_seconds: seconds, geo_scenes: [], narration: narration ? [{ id: id * 10, text: "متن", estimated_duration_seconds: narration }] : [] });
  it("adds storyboard scenes in order with narration under each scene", () => {
    const next = insertScenes(content(), [scene(1, 4), scene(2, 6, 3)], { narration: true });
    expect(next.tracks[0].clips.map(item => [item.storyboard_scene_id, item.start_ms, item.duration_ms])).toEqual([[1, 0, 4000], [2, 4000, 6000]]);
    expect(next.tracks[2].clips[0]).toMatchObject({ kind: "narration", narration_segment_id: 20, text: "متن", start_ms: 4000, duration_ms: 3000 });
  });
  it("imports cues once", () => {
    const cues = [{ start_ms: 0, end_ms: 900, text: "اردو" }, { start_ms: 1000, end_ms: 2000, text: "b" }], first = insertCues(content(), cues);
    expect(first.added).toBe(2);
    expect(first.content.tracks[3]).toMatchObject({ kind: "subtitle" });
    expect(insertCues(first.content, cues).added).toBe(0);
  });
  it("reuses a matching track or makes one", () => {
    expect(trackFor(content(), "visual", "v2")[1]).toBe("v2");
    expect(trackFor(content(), "visual", "a1")[1]).toBe("v1");
    expect(trackFor(content(), "subtitle")[0].tracks).toHaveLength(4);
    expect(removeTrack(addTrack(content(), "audio"), "a1").tracks.filter(track => track.kind === "audio")).toHaveLength(1);
  });
});

describe("what shows at a moment", () => {
  const value = content(clip("a", 0, 2000, { fade_in_ms: 1000 }), clip("b", 2000, 2000, { crossfade_ms: 500, fade_out_ms: 1000 }));
  it("keeps the earlier clip beneath a crossfade", () => {
    expect(visibleAt(value, 2250).map(layer => [layer.clip.uid, layer.opacity])).toEqual([["a", 1], ["b", 0.5]]);
    expect(visibleAt(value, 2600).map(layer => layer.clip.uid)).toEqual(["b"]);
  });
  it("fades in and out", () => { expect(fadeLevel(at(value, "a"), 250)).toBe(0.25); expect(fadeLevel(at(value, "b"), 3750)).toBe(0.25); });
  it("skips hidden tracks", () => expect(visibleAt({ ...value, tracks: value.tracks.map(track => ({ ...track, hidden: true })) }, 500)).toEqual([]));
  it("knows which clips can crossfade", () => { expect(isTouching(at(value, "a"), at(value, "b"))).toBe(true); expect(isTouching(at(value, "a"), clip("c", 2100, 100))).toBe(false); });
});

it("snaps to nearby edges only", () => { const value = content(clip("a", 1000, 1000)); expect(snap(value, 1950, 100)).toBe(2000); expect(snap(value, 1500, 100)).toBe(1500); expect(snap(value, 1950, 100, [], "a")).toBe(1950); });
it("reports the end of the last clip", () => { expect(contentDuration(content(clip("a", 1000, 1000)))).toBe(2000); expect(contentDuration(content())).toBe(0); });
it("updates one clip", () => expect(at(updateClip(content(clip("a", 0, 1000)), "a", { volume: 0.5 }), "a").volume).toBe(0.5));
it("formats times", () => { expect(formatTime(61_500, true)).toBe("1:01.5"); expect(formatTime(3_661_000)).toBe("1:01:01"); });
