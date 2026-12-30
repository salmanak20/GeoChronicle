import { describe, expect, it } from "vitest";
import contract from "../../../../../packages/contracts/map-camera.json";
import type { CameraKeyframe } from "../../types/geo";
import { addKeyframe, cameraDuration, changeKeyframe, keyframeProblem, project, removeKeyframe, stretch, viewAt } from "./camera";

const frame = (time_ms: number, more: Partial<CameraKeyframe> = {}): CameraKeyframe => ({ time_ms, lat: 10, lon: 20, zoom: 3, bearing: 0, easing: "smooth", path: "direct", ...more });

describe("the camera shared with the exported video", () => {
  it.each(contract.moves.map(move => [move.name, move] as const))("follows the contract: %s", (_, move) => {
    for (const { ms, view } of move.views) {
      const got = viewAt(move.keyframes as CameraKeyframe[], ms);
      [got.x, got.y, got.zoom, got.bearing].forEach((value, index) => expect(value).toBeCloseTo(view[index], 5));
    }
  });
  it("puts places where the export puts them", () => {
    for (const { view: [x, y, zoom, bearing], size, point, screen } of contract.projection) {
      project({ x, y, zoom, bearing }, size[0], size[1], point as [number, number]).forEach((value, index) => expect(value).toBeCloseTo(screen[index], 1));
    }
  });
});

describe("editing keyframes", () => {
  it("adds, reorders, and removes while the first stays at zero", () => {
    let frames = addKeyframe(addKeyframe([], frame(0)), frame(0, { zoom: 6 }));
    expect(frames.map(item => item.time_ms)).toEqual([0, 3000]);
    frames = changeKeyframe(addKeyframe(frames, frame(0, { zoom: 9 })), 2, { time_ms: 1000 });
    expect(frames.map(item => [item.time_ms, item.zoom])).toEqual([[0, 3], [1000, 9], [3000, 6]]);
    expect(removeKeyframe(frames, 0).map(item => item.time_ms)).toEqual([0, 2000]);
    expect(removeKeyframe([frame(0)], 0)).toEqual([]);
  });
  it("changes the length of the whole move", () => {
    const frames = stretch([frame(0), frame(1000), frame(4000)], 8000);
    expect(frames.map(item => item.time_ms)).toEqual([0, 2000, 8000]);
    expect(cameraDuration({ keyframes: frames })).toBe(8000);
  });
  it("explains what is wrong", () => {
    expect(keyframeProblem([frame(0), frame(50)])).toMatch(/apart/);
    expect(keyframeProblem([frame(0, { lat: Number.NaN })])).toMatch(/Latitude/);
    expect(keyframeProblem([frame(0), frame(700_000)])).toMatch(/10 minutes/);
    expect(keyframeProblem([frame(0), frame(100)])).toBeNull();
  });
});
