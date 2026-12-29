import { describe, expect, it } from "vitest";
import type { TextPreset } from "../../types/production";
import { historyLayout, historyProblem, PRESETS, textClip, textCss, textLines, yearLabel } from "./titles";

const history = PRESETS.history.style;

it("offers presets the backend accepts", () => {
  for (const key of Object.keys(PRESETS) as TextPreset[]) {
    const clip = textClip(key), style = clip.text_style!; expect(style.preset).toBe(key); expect(clip.text.trim()).not.toBe(""); expect(clip.fade_in_ms + clip.fade_out_ms).toBeLessThan(clip.duration_ms);
    expect(style.size).toBeGreaterThanOrEqual(12); expect(style.size).toBeLessThanOrEqual(300); expect(style.color).toMatch(/^#[0-9a-f]{6}$/); expect(Boolean(style.history)).toBe(key === "history"); if (style.history) expect(historyProblem(style.history)).toBeNull();
  }
});
it("places text by its anchor and sizes it by line height, as FFmpeg does", () => {
  const { block, box, detail } = textCss({ ...PRESETS.lower_third.style, size: 108 }, 1.25);
  expect(block).toMatchObject({ left: "7%", top: "88%", transform: "translate(0, -100%)", maxWidth: "55%", fontSize: "8cqmin", lineHeight: 1.25 }); expect(box!.background).toBe("rgba(0, 0, 0, 0.7)"); expect(detail.fontSize).toBe("68%");
  expect(textCss(PRESETS.caption.style, 1.3).block.WebkitTextStroke).toContain("#000000"); expect(textCss(PRESETS.title.style, 1.3).box).toBeNull();
});
it("makes the first line the main one", () => { expect(textLines("  Name\nRole\nPlace ")).toEqual(["Name", "Role\nPlace"]); expect(textLines("Only")).toEqual(["Only", ""]); });
describe("historical timeline", () => {
  const labels = (from_year: number, to_year: number, start = 1900, end = 2000) => historyLayout(history, { start, end, from_year, to_year }, 1.33).labels.map(label => label.text);
  it("labels the ends and the period, without crowding", () => { expect(labels(1914, 1918)).toEqual(["1900", "2000", "1914 – 1918"]); expect(labels(1900, 1905)).toEqual(["2000", "1900 – 1905"]); expect(labels(1990, 2000)).toEqual(["1900", "1990 – 2000"]); expect(labels(-44, -44, -100, 100)).toEqual(["100 BCE", "100", "44 BCE"]); expect(yearLabel(-1)).toBe("1 BCE"); });
  it("explains impossible years", () => {
    expect(historyProblem({ start: 1, end: 2, from_year: 0, to_year: 2 })).toContain("no year 0"); expect(historyProblem({ start: 5, end: 5, from_year: 5, to_year: 5 })).toContain("end after"); expect(historyProblem({ start: 1, end: 9, from_year: 7, to_year: 3 })).toContain("in order"); expect(historyProblem({ start: NaN, end: 9, from_year: 7, to_year: 8 })).toContain("whole years");
  });
});
