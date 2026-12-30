import { describe, expect, it } from "vitest";
import type { Clip, MediaAsset, SourceMap, TimelineContent, TimelineDefaults, Track } from "../../types/production";
import { addChapter, addText, applyColorToAll, chaptersFromTimeline, closeGap, detachAudio, duplicateClip, editPoint, insertMapSequence, joinWithDefaults, moveTrack, removeChapter, reorderClip, rippleRemove, splitClip, stepFrame, updateChapter, withDefaults } from "./editModel";
import { NEUTRAL } from "./effects";
import { clipEnd, findClip, insertClips, makeClip, mapClip, moveClip, placeNarration, removeClip, removeTrack, snap, snapMove, trackFor, trimEnd, trimStart, updateClip, updateTrack } from "./timelineModel";

const assets = new Map([[1, { id: 1, kind: "video", name: "v.mp4", duration_ms: 10_000, has_audio: true } as MediaAsset]]);
const clip = (uid: string, start_ms: number, duration_ms: number, more: Partial<Clip> = {}) => makeClip({ kind: "geo_scene", geo_scene_id: 1, uid, label: uid, start_ms, duration_ms, ...more });
const footage = (uid: string, start_ms: number, duration_ms: number, more: Partial<Clip> = {}) => makeClip({ kind: "asset", asset_id: 1, uid, label: uid, start_ms, duration_ms, ...more });
const track = (uid: string, kind: Track["kind"], clips: Clip[] = [], more: Partial<Track> = {}): Track => ({ uid, kind, name: uid, hidden: false, muted: false, locked: false, volume: 1, role: "standard", duck: false, clips, ...more });
const content = (...clips: Clip[]): TimelineContent => ({ name: "T", chapters: [], subtitle_style: { font_size: 48, color: "#ffffff", background: "outline", background_color: "#000000", position: "bottom" }, export_settings: { resolution: "720p", fps: 30, quality: "standard" }, tracks: [track("v1", "visual", clips), track("v2", "visual"), track("a1", "audio")] });
const layout = (value: TimelineContent, index = 0) => value.tracks[index].clips.map(item => [item.uid, item.start_ms, clipEnd(item)]);
const at = (value: TimelineContent, uid: string) => findClip(value, uid)!.clip;

describe("moving maps", () => {
  const map = { id: 21, name: "Route", storyboard_scene_id: null, markers: 0, routes: 1, regions: 0, places: [], camera_ms: 12_000 };
  it("last as long as their camera, and keep their place in the move when cut", () => {
    expect(mapClip(map).duration_ms).toBe(12_000); expect(mapClip({ ...map, camera_ms: 0 }).duration_ms).toBe(5000);
    const base = content(clip("map", 0, 12_000)), { content: next, uid } = splitClip(base, "map", 5000, assets);
    expect(at(next, uid)).toMatchObject({ start_ms: 5000, source_in_ms: 5000, duration_ms: 7000 }); expect(at(trimStart(base, "map", 2000, assets), "map")).toMatchObject({ start_ms: 2000, source_in_ms: 2000 });
  });
  it("get no extra zoom in a sequence", () => { const next = insertMapSequence(content(), [map, { ...map, id: 22, camera_ms: 0 }], { transition: "crossfade", labels: false, visualTrack: "v1" }); const [first, second] = next.tracks[0].clips; expect(first).toMatchObject({ duration_ms: 12_000, effects: { move_to: null } }); expect(second.effects.move_to).not.toBeNull(); });
});

describe("template defaults", () => {
  const picture = new Map([[2, { id: 2, kind: "image", name: "p.png" } as MediaAsset]]), look = { ...NEUTRAL, look: "sepia" as const }, defaults = { text_styles: {}, transition: "crossfade", transition_ms: 800, picture_ms: 7000, look } as TimelineDefaults;
  it("set the length, look, and transition of added pictures", () => {
    const added = withDefaults([makeClip({ kind: "asset", asset_id: 2, uid: "new", label: "p", start_ms: 0, duration_ms: 5000 })], defaults, picture); expect(added[0]).toMatchObject({ duration_ms: 7000, effects: { look: "sepia" } });
    const joined = joinWithDefaults(insertClips(content(clip("one", 0, 4000)), "v1", added, 4000), ["new"], defaults); expect(at(joined, "new")).toMatchObject({ crossfade_ms: 800, effects: { look: "sepia", transition: "crossfade" } });
    expect(joinWithDefaults(insertClips(content(clip("one", 0, 3000)), "v1", added, 4000), ["new"], defaults).tracks[0].clips[1].crossfade_ms).toBe(0); expect(withDefaults(added, null, picture)).toBe(added);
  });
});

describe("generated narration", () => {
  const speech = { id: 8, kind: "audio", name: "speech.wav", duration_ms: 4200 } as MediaAsset, narration = (uid: string, start_ms: number, segment: number) => makeClip({ kind: "narration", narration_segment_id: segment, uid, label: uid, start_ms, duration_ms: 3000 });
  const base = { ...content(), tracks: [track("n", "audio", [narration("a", 0, 31), narration("b", 4000, 32)], { role: "narration" })] };
  it("fills its own clip without covering the next one", () => { const next = placeNarration(base, speech, 31, "x"); expect(at(next, "a")).toMatchObject({ asset_id: 8, duration_ms: 4000 }); expect(at(next, "b").asset_id).toBeNull(); expect(at(placeNarration(base, speech, 32, "x"), "b")).toMatchObject({ asset_id: 8, duration_ms: 4200 }); });
  it("goes to the end of the narration track otherwise", () => { expect(layout(placeNarration(base, speech, null, "Voice"))[2].slice(1)).toEqual([7000, 11_200]); expect(placeNarration(content(), speech, null, "Voice").tracks.find(item => item.uid === "a1")!.clips).toHaveLength(1); });
});

describe("splitting", () => {
  it("keeps the source, transitions, and the following crossfade in step", () => {
    const base = content(clip("zero", 0, 1000), footage("one", 1000, 4000, { source_in_ms: 500, crossfade_ms: 800, fade_out_ms: 0 }), clip("two", 5000, 2000, { crossfade_ms: 500 }));
    const { content: next, uid } = splitClip(base, "one", 2500, assets), second = at(next, uid);
    expect(layout(next)).toEqual([["zero", 0, 1000], ["one", 1000, 2500], [uid, 2500, 5000], ["two", 5000, 7000]]);
    expect(at(next, "one")).toMatchObject({ source_in_ms: 500, crossfade_ms: 800, fade_out_ms: 0 }); expect(second).toMatchObject({ source_in_ms: 2000, crossfade_ms: 0, fade_in_ms: 0 }); expect(at(next, "two").crossfade_ms).toBe(500);
  });
  it("continues a movement across the cut", () => {
    const effects = { ...NEUTRAL, easing: "linear" as const, move_to: { scale: 2, x: 0, y: 0 } }, { content: next, uid } = splitClip(content(clip("one", 0, 4000, { effects, fade_out_ms: 1000 })), "one", 1000, assets);
    expect(at(next, "one").effects.move_to!.scale).toBe(1.25); expect(at(next, uid).effects).toMatchObject({ placement: { scale: 1.25 }, move_to: { scale: 2 } }); expect(at(next, "one").fade_out_ms).toBe(0); expect(at(next, uid).fade_out_ms).toBe(1000);
  });
  it("does nothing at or outside the edges", () => { const base = content(clip("one", 0, 1000)); for (const time of [0, 50, 950, 5000]) expect(splitClip(base, "one", time, assets).content).toBe(base); });
});

describe("arranging", () => {
  const base = content(clip("one", 0, 1000), clip("two", 1000, 2000, { crossfade_ms: 900 }), clip("three", 4000, 500));
  it("duplicates into the next free space", () => { const { content: next, uid } = duplicateClip(base, "one"); expect(layout(next).find(row => row[0] === uid)).toEqual([uid, 3000, 4000]); expect(at(next, uid)).toMatchObject({ label: "one", crossfade_ms: 0 }); });
  it("closes gaps with and without removing", () => {
    expect(layout(rippleRemove(base, "one"))).toEqual([["two", 0, 2000], ["three", 3000, 3500]]); expect(at(rippleRemove(base, "one"), "two").crossfade_ms).toBe(0);
    expect(layout(closeGap(base, "three"))[2]).toEqual(["three", 3000, 3500]); expect(closeGap(base, "two")).toBe(base);
  });
  it("swaps neighbours and repairs crossfades", () => {
    expect(layout(reorderClip(base, "one", 1))).toEqual([["two", 0, 2000], ["one", 2000, 3000], ["three", 4000, 4500]]); expect(at(reorderClip(base, "one", 1), "two").crossfade_ms).toBe(0);
    expect(layout(reorderClip(base, "three", -1))).toEqual([["one", 0, 1000], ["three", 1000, 1500], ["two", 2500, 4500]]); expect(reorderClip(base, "one", -1)).toBe(base);
  });
  it("lands on edges first and the grid second", () => {
    expect(snapMove(base, { uid: "x", duration_ms: 700 }, 3260, 100, [], 250)).toBe(3300); expect(snapMove(base, { uid: "x", duration_ms: 700 }, 5230, 100, [], 250)).toBe(5250); expect(snapMove(base, { uid: "x", duration_ms: 700 }, 5230, 100)).toBe(5230);
    expect(snap({ ...base, chapters: [{ uid: "ch", title: "A", start_ms: 7000 }] }, 7040, 100)).toBe(7000);
  });
});

describe("tracks", () => {
  it("leaves a locked track exactly as it is", () => {
    const base = updateTrack(content(footage("one", 0, 1000), footage("two", 2000, 1000)), "v1", { locked: true });
    const edits = [moveClip(base, "one", 5000), trimStart(base, "one", 500, assets), trimEnd(base, "one", 500, assets), removeClip(base, "one"), updateClip(base, "one", { label: "x" }), splitClip(base, "one", 500, assets).content, duplicateClip(base, "one").content, rippleRemove(base, "one"), closeGap(base, "two"), reorderClip(base, "one", 1), detachAudio(base, "one", assets).content, insertClips(base, "v1", [clip("new", 0, 100)], 9000), applyColorToAll(base, { ...NEUTRAL, look: "sepia" }), removeTrack(base, "v1")];
    for (const next of edits) expect(next).toEqual(base);
    expect(trackFor(base, "visual", "v1")[1]).toBe("v2");
    const other = moveClip(insertClips(base, "v2", [clip("free", 0, 500)], 0), "free", 4000, "v1"); expect(findClip(other, "free")!.track.uid).toBe("v2");
  });
  it("moves among tracks of its kind, with the top picture layer listed first", () => {
    const base = content(); expect(moveTrack(base, "v1", "up").tracks.map(row => row.uid)).toEqual(["v2", "v1", "a1"]); expect(moveTrack(base, "v1", "down")).toBe(base); expect(moveTrack(base, "a1", "up")).toBe(base);
  });
  it("keeps narration off music tracks", () => {
    const base = content(); base.tracks[2] = { ...base.tracks[2], role: "music" }; const [next, uid] = trackFor(base, "audio", null, "narration");
    expect(next.tracks.find(row => row.uid === uid)).toMatchObject({ role: "narration", name: "Narration 1", duck: false });
  });
  it("separates sound in sync, on a free track", () => {
    const base = content(footage("one", 1000, 3000, { source_in_ms: 700, volume: 0.8 })), { content: next, uid } = detachAudio(base, "one", assets);
    expect(at(next, "one").muted).toBe(true); expect(findClip(next, uid)).toMatchObject({ track: { uid: "a1" }, clip: { start_ms: 1000, duration_ms: 3000, source_in_ms: 700, volume: 0.8, muted: false } });
    const busy = insertClips(base, "a1", [footage("music", 0, 9000)], 0), moved = detachAudio(busy, "one", assets); expect(findClip(moved.content, moved.uid)!.track.name).toBe("Audio 2");
  });
});

describe("titles and maps", () => {
  it("puts titles above the pictures, on a new track when the place is taken", () => {
    const first = addText(content(clip("one", 0, 9000)), "title", 1000); expect(findClip(first.content, first.uid)).toMatchObject({ track: { uid: "v2" }, clip: { kind: "text", start_ms: 1000 } });
    const second = addText(first.content, "location", 2000, "Lahore"), found = findClip(second.content, second.uid)!; expect(found.track.name).toBe("Titles"); expect(found.clip).toMatchObject({ text: "Lahore", start_ms: 2000 }); expect(second.content.tracks.slice(-1)[0].uid).toBe(found.track.uid);
    expect(addText(second.content, "date", 2500).content.tracks.slice(-1)[0].name).toBe("Titles 2");
    const empty = addText({ ...content(), tracks: [] }, "title", 0); expect(empty.content.tracks.map(row => row.name)).toEqual(["Video 1", "Titles"]);
  });
  it("joins maps with blends, movement, and labels", () => {
    const maps = [1, 2, 3].map(id => ({ id, name: `Map ${id}`, places: [] } as unknown as SourceMap)), next = insertMapSequence(content(clip("one", 0, 2000)), maps, { transition: "dissolve", labels: true }), placed = next.tracks[0].clips.slice(1);
    expect(placed.map(item => [item.start_ms, item.crossfade_ms, item.effects.transition])).toEqual([[2000, 1000, "dissolve"], [8000, 1000, "dissolve"], [14_000, 1000, "dissolve"]]); expect(placed.every(item => item.effects.move_to)).toBe(true);
    expect(next.tracks[1].clips.map(item => [item.text, item.start_ms])).toEqual([["Map 1", 3000], ["Map 2", 9000], ["Map 3", 15_000]]);
    expect(insertMapSequence(content(), maps, { transition: "crossfade", labels: false }).tracks[0].clips.map(item => item.crossfade_ms)).toEqual([0, 1000, 1000]);
  });
  it("copies colors but not movement to every picture", () => {
    const base = addText(content(clip("one", 0, 1000)), "title", 0).content, next = applyColorToAll(base, { ...NEUTRAL, look: "faded", contrast: 10, opacity: 0.2 }); expect(at(next, "one").effects).toMatchObject({ look: "faded", contrast: 10, opacity: 1 }); expect(next.tracks[1].clips[0].effects.look).toBe("none");
  });
});

describe("chapters and navigation", () => {
  it("adds, edits, orders, and removes chapters", () => {
    const { content: one, uid } = addChapter(content(), 5000), two = addChapter(one, 1000, "Origins").content; expect(two.chapters.map(item => item.title)).toEqual(["Origins", "Chapter 1"]);
    expect(addChapter(two, 5030).uid).toBe(uid); expect(updateChapter(two, uid, { start_ms: 0 }).chapters[0].uid).toBe(uid); expect(removeChapter(two, uid).chapters).toHaveLength(1);
  });
  it("finds chapters in scenes and headings", () => {
    const base = addText(content(makeClip({ kind: "storyboard_scene", storyboard_scene_id: 1, label: "Opening", start_ms: 0, duration_ms: 4000 })), "heading", 6000, "The trade routes\nmore").content;
    const next = chaptersFromTimeline(base); expect(next.chapters.map(item => [item.title, item.start_ms])).toEqual([["Opening", 0], ["The trade routes", 6000]]); expect(chaptersFromTimeline(next).chapters).toHaveLength(2);
  });
  it("steps through cuts and whole frames", () => {
    const base = content(clip("one", 1000, 1000)); expect([editPoint(base, 0, 1), editPoint(base, 1000, 1), editPoint(base, 1500, -1), editPoint(base, 0, -1), editPoint(base, 2000, 1)]).toEqual([1000, 2000, 1000, null, null]);
    let time = 0; for (let frame = 0; frame < 100; frame++) time = stepFrame(time, 24, 1); expect(time).toBeCloseTo(100_000 / 24); for (let frame = 0; frame < 100; frame++) time = stepFrame(time, 24, -1); expect(time).toBe(0); expect(stepFrame(0, 30, -1)).toBe(0);
  });
});
