import { describe, expect, it } from "vitest";
import contract from "../../../../../packages/contracts/clip-effects.json";
import type { Effects, MediaAsset, TimelineContent } from "../../types/production";
import { colorMatrix, dissolveLevel, duckLevel, hasEffects, isMoving, mergeSpans, motionEffects, motionOf, MOTIONS, NEUTRAL, placementAt, placementCss, speechSpans, svgMatrix, type Motion, type Span } from "./effects";
import { addTrack, insertClips, makeClip, pictureLevel, updateTrack } from "./timelineModel";

describe("the renderer and the preview agree", () => {
  it.each(contract.colour)("on color: $name", ({ effects, matrix }) => {
    const result = colorMatrix({ ...NEUTRAL, ...effects } as Effects);
    if (!matrix) { expect(result).toBeNull(); return; }
    matrix.flat().forEach((value, index) => expect(result!.flat()[index]).toBeCloseTo(value, 4));
  });
  it("on when and how far music is lowered", () => {
    const spans = mergeSpans((contract.ducking.speech as Span[]).map(([start, end]) => [start * 1000, end * 1000]));
    expect(spans).toEqual(contract.ducking.merged.map(([start, end]) => [start * 1000, end * 1000]));
    for (const [time, level] of contract.ducking.levels) expect(duckLevel(time * 1000, spans)).toBeCloseTo(level, 4);
  });
});

describe("movement", () => {
  const moving: Effects = { ...NEUTRAL, easing: "linear", move_to: { scale: 2, x: 10, y: -20 } };
  it("moves between two placements and holds outside them", () => {
    expect(placementAt(moving, 0.5)).toEqual({ scale: 1.5, x: 5, y: -10 });
    expect(placementAt(moving, 1.4)).toEqual({ scale: 2, x: 10, y: -20 }); expect(placementAt(moving, -1)).toEqual({ scale: 1, x: 0, y: 0 });
    expect(placementAt({ ...moving, easing: "smooth" }, 0.25).x).toBeCloseTo(1.5625);
  });
  it("recognizes every preset, and keeps pans inside the picture", () => {
    for (const name of Object.keys(MOTIONS) as Motion[]) {
      const effects = { ...NEUTRAL, ...motionEffects(name) };
      expect(motionOf(effects)).toBe(name); expect(isMoving(effects)).toBe(name !== "none");
      for (const place of [effects.placement, effects.move_to]) if (place) expect(Math.max(Math.abs(place.x), Math.abs(place.y))).toBeLessThanOrEqual((place.scale - 1) * 50);
    }
    expect(motionOf(moving)).toBe("custom");
  });
  it("writes the CSS the stage uses", () => {
    expect(placementCss({ scale: 1, x: 0, y: 0 })).toBeUndefined(); expect(placementCss({ scale: 1.5, x: 10, y: -5 })).toBe("translate(10%, -5%) scale(1.5)");
    expect(svgMatrix([[1, 0, 0, 0.2], [0, 1, 0, 0], [0, 0, 1, 0]])).toBe("1 0 0 0 0.2 0 1 0 0 0 0 0 1 0 0 0 0 0 1 0");
  });
  it("marks only clips that look different", () => { expect(hasEffects(NEUTRAL)).toBe(false); expect(hasEffects({ ...NEUTRAL, transition: "dissolve" })).toBe(false); expect(hasEffects({ ...NEUTRAL, opacity: 0.5 })).toBe(true); expect(hasEffects(moving)).toBe(true); });
});

it("shows a dissolve as its average coverage, and still fades out", () => {
  expect([0, 0.25, 0.5, 0.75, 1].map(dissolveLevel)).toEqual([0, 0.1875, 0.5, 0.8125, 1]);
  const clip = makeClip({ kind: "geo_scene", start_ms: 1000, duration_ms: 4000, crossfade_ms: 1000, fade_out_ms: 1000, effects: { ...NEUTRAL, transition: "dissolve" } });
  expect(pictureLevel(clip, 1250)).toBeCloseTo(0.1875); expect(pictureLevel(clip, 3000)).toBe(1); expect(pictureLevel(clip, 4500)).toBeCloseTo(0.5); expect(pictureLevel({ ...clip, effects: NEUTRAL }, 1250)).toBeCloseTo(0.25);
});

it("finds narration that is really heard", () => {
  const assets = new Map([[1, { id: 1, has_audio: true } as MediaAsset], [2, { id: 2, has_audio: false } as MediaAsset]]);
  let content = addTrack(addTrack({ tracks: [], chapters: [] } as unknown as TimelineContent, "audio"), "audio", { role: "narration" });
  const [first, second] = content.tracks, voice = (start_ms: number, more = {}) => makeClip({ kind: "narration", asset_id: 1, start_ms, duration_ms: 1000, ...more });
  content = insertClips(content, first.uid, [voice(0)], 0); content = insertClips(content, first.uid, [voice(0, { asset_id: null })], 3000); content = insertClips(content, first.uid, [voice(0, { muted: true })], 6000);
  content = insertClips(content, second.uid, [makeClip({ kind: "asset", asset_id: 1, start_ms: 0, duration_ms: 1000 })], 9000);
  expect(speechSpans(content, assets)).toEqual([[0, 1000], [9000, 10_000]]);
  expect(speechSpans(updateTrack(content, second.uid, { muted: true }), assets)).toEqual([[0, 1000]]); expect(speechSpans(updateTrack(content, first.uid, { volume: 0 }), assets)).toEqual([[9000, 10_000]]);
});
