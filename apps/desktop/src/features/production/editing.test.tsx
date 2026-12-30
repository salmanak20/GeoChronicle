import { act, createEvent, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Clip, MediaAsset, Timeline, TimelineContent, Track } from "../../types/production";
import { NEUTRAL } from "./effects";
import { ProductionWorkspace } from "./ProductionWorkspace";
import { makeClip } from "./timelineModel";
import { textClip } from "./titles";

const { invoke } = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

const asset = (id: number, kind: MediaAsset["kind"], name: string): MediaAsset => ({ id, project_id: 3, kind, name, size_bytes: 2048, duration_ms: kind === "image" ? null : 8000, width: null, height: null, has_audio: kind !== "image", details: {}, available: true, has_thumbnail: false, created_at: "" });
const track = (uid: string, kind: Track["kind"], name: string, clips: Clip[] = [], more: Partial<Track> = {}): Track => ({ uid, kind, name, hidden: false, muted: false, locked: false, volume: 1, role: "standard", duck: false, clips, ...more });
const map = (uid: string, start_ms: number, duration_ms: number, more: Partial<Clip> = {}) => makeClip({ kind: "geo_scene", geo_scene_id: 21, uid, label: uid, start_ms, duration_ms, ...more });
const scene = (id: number, name: string) => ({ id, name, storyboard_scene_id: null, markers: 1, routes: 0, regions: 0, places: ["Samarkand"] });

let stored: Timeline;
const saved = () => invoke.mock.calls.filter(call => call[0] === "save_production_timeline").slice(-1)[0]?.[1].payload as TimelineContent;
const soon = (check: () => void) => waitFor(check, { timeout: 3000 });

beforeEach(() => {
  vi.restoreAllMocks(); invoke.mockReset();
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(); vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
  stored = { id: 5, project_id: 3, name: "Main", revision: 1, duration_ms: 0, issues: [], updated_at: "", chapters: [], subtitle_style: { font_size: 48, color: "#ffffff", background: "outline", background_color: "#000000", position: "bottom" }, export_settings: { resolution: "1080p", fps: 30, quality: "standard" }, tracks: [track("v1", "visual", "Video 1", [map("first", 0, 4000), map("second", 4000, 4000)]), track("a1", "audio", "Audio 1")] };
  const replies: Record<string, (args: { payload?: TimelineContent & { revision: number } }) => unknown> = {
    get_project: () => ({ id: 3, name: "Film", aspect_ratio: "16:9" }), list_media_assets: () => [asset(1, "image", "photo.png"), asset(2, "audio", "music.mp3"), asset(3, "video", "film.mp4")], production_sources: () => ({ storyboards: [], geo_scenes: [scene(21, "Trade map"), scene(22, "Empire map")] }),
    list_production_timelines: () => [{ id: 5, name: "Main", updated_at: "" }], get_production_timeline: () => stored, list_production_renders: () => [], production_engine_status: () => ({ available: true, version: "9.0", missing: [], message: null }),
    production_fonts: () => [{ name: "Georgia", line_height: 1.136 }, { name: "Segoe UI", line_height: 1.33 }], save_production_timeline: ({ payload }) => { const { revision, ...content } = payload!; stored = { ...stored, ...content, revision: revision + 1 }; return stored; },
  };
  invoke.mockImplementation((command: string, args) => Promise.resolve(replies[command]?.(args)));
});

const open = async () => { const view = render(<ProductionWorkspace projectId={3} render={null} onRender={() => {}} onSelectProject={() => {}} onBack={() => {}} />); await screen.findByRole("region", { name: "Production timeline" }); await act(async () => {}); /* The preview follows the clock from just after it appears. */ return { user: userEvent.setup(), ...view }; };
const item = (name: string | RegExp) => screen.getByRole("listitem", { name });
const pick = async (user: ReturnType<typeof userEvent.setup>, name: RegExp) => { await user.click(item(name)); act(() => (document.activeElement as HTMLElement).blur()); };
const seek = (ms: number) => fireEvent.pointerDown(screen.getByTestId("ruler"), { clientX: 148 + ms * 0.05, buttons: 1 });
const position = () => screen.getByLabelText("Playhead position").textContent;

describe("clip tools", () => {
  it("splits, duplicates, and removes, with undo and redo for each step", async () => {
    const { user } = await open(); expect(screen.getByRole("button", { name: "Split" })).toBeDisabled();
    await pick(user, /^first/); seek(2000); await user.click(screen.getByRole("button", { name: "Split" })); expect(screen.getAllByRole("listitem", { name: /^first/ })).toHaveLength(2);
    await user.keyboard("{Control>}d{/Control}"); expect(item("first, 0:08.0 to 0:10.0")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo" })); await user.click(screen.getByRole("button", { name: "Undo" })); expect(item("first, 0:00.0 to 0:04.0")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Redo" })); await user.click(screen.getByRole("button", { name: "Redo" })); expect(screen.getAllByRole("listitem", { name: /^first/ })).toHaveLength(3);
    await soon(() => expect(saved().tracks[0].clips.map(clip => [clip.label, clip.start_ms, clip.duration_ms])).toEqual([["first", 0, 2000], ["first", 2000, 2000], ["second", 4000, 4000], ["first", 8000, 2000]]));
  });
  it("offers clip commands on right-click and closes gaps", async () => {
    const { user } = await open(); fireEvent.contextMenu(item(/^first/), { clientX: 200, clientY: 50 });
    const menu = screen.getByRole("menu", { name: "Clip options" }); expect(within(menu).getByRole("menuitem", { name: /Move before previous/ })).toBeDisabled(); expect(within(menu).getByRole("menuitem", { name: /Split/ })).toBeDisabled();
    await user.keyboard("{Escape}"); expect(screen.queryByRole("menu")).toBeNull();
    fireEvent.contextMenu(item(/^first/)); await user.click(screen.getByRole("menuitem", { name: "Move after next clip" })); expect(item("second, 0:00.0 to 0:04.0")).toBeInTheDocument();
    await pick(user, /^second/); await user.keyboard("{Shift>}{Delete}{/Shift}"); expect(item("first, 0:00.0 to 0:04.0")).toBeInTheDocument(); expect(screen.queryByRole("listitem", { name: /^second/ })).toBeNull();
  });
  it("snaps to the grid when one is chosen", async () => {
    const { user } = await open(); await user.selectOptions(screen.getByLabelText("Snap grid"), "1000"); act(() => (document.activeElement as HTMLElement).blur());
    const drag = (to: number) => { const clip = item(/^second/); fireEvent.pointerDown(clip, { clientX: 100, button: 0 }); fireEvent.pointerMove(clip, { clientX: to }); fireEvent.pointerUp(clip); };
    drag(205); expect(item("second, 0:06.0 to 0:10.0")).toBeInTheDocument(); await user.keyboard("n"); expect(screen.getByRole("button", { name: "Snap" })).toHaveAttribute("aria-pressed", "false"); drag(155); expect(item("second, 0:07.1 to 0:11.1")).toBeInTheDocument();
  });
  it("takes material dropped from the panels, on suitable tracks only", async () => {
    await open(); const drop = (name: string, lane: string, x: number) => {
      const source = screen.getByText(name).closest("[draggable=true]")!, target = screen.getByLabelText(`${lane} track`), dataTransfer = { setData: () => {}, effectAllowed: "", dropEffect: "" };
      fireEvent.dragStart(source, { dataTransfer }); const over = createEvent.dragOver(target, { dataTransfer }); Object.defineProperty(over, "clientX", { value: x }); fireEvent(target, over); fireEvent.drop(target, { dataTransfer }); fireEvent.dragEnd(source); return over.defaultPrevented;
    };
    expect(drop("photo.png", "Audio 1", 648)).toBe(false); expect(screen.queryByRole("listitem", { name: /photo/ })).toBeNull();
    expect(drop("photo.png", "Video 1", 648)).toBe(true); expect(item("photo.png, 0:10.0 to 0:15.0")).toBeInTheDocument(); expect(drop("film.mp4", "Audio 1", 248)).toBe(true); expect(item("film.mp4, 0:02.0 to 0:10.0")).toBeInTheDocument();
  });
});

describe("tracks", () => {
  it("locks against every kind of edit, and unlocks", async () => {
    const { user } = await open(); await user.click(screen.getByRole("button", { name: "Lock Video 1" })); await pick(user, /^first/);
    expect(screen.getByText(/This track is locked/)).toBeInTheDocument(); expect(screen.getByLabelText("Length")).toBeDisabled(); expect(screen.getByRole("button", { name: "Remove Video 1" })).toBeDisabled();
    act(() => item(/^first/).focus()); await user.keyboard("{ArrowRight}{Delete}"); await user.keyboard("{Control>}d{/Control}"); expect(item("first, 0:00.0 to 0:04.0")).toBeInTheDocument();
    fireEvent.pointerDown(item(/^second/), { clientX: 100, button: 0 }); fireEvent.pointerMove(item(/^second/), { clientX: 300 }); fireEvent.pointerUp(item(/^second/)); expect(item("second, 0:04.0 to 0:08.0")).toBeInTheDocument();
    await soon(() => expect(saved().tracks[0].locked).toBe(true)); await user.click(screen.getByRole("button", { name: "Unlock Video 1" })); act(() => item(/^first/).focus()); await user.keyboard("{Delete}"); expect(screen.queryByRole("listitem", { name: /^first/ })).toBeNull();
  });
  it("sets levels, uses, and lowering for narration", async () => {
    const { user } = await open(); await user.click(screen.getByRole("button", { name: "Audio" })); await user.selectOptions(screen.getByLabelText("Audio 1 is used for"), "music"); expect(screen.getByLabelText("Lower while narration is heard")).toBeChecked();
    fireEvent.change(screen.getByLabelText("Volume of Audio 1"), { target: { value: "60" } }); await user.click(screen.getByRole("button", { name: "+ Narration track" }));
    await soon(() => expect(saved().tracks.slice(1)).toMatchObject([{ role: "music", duck: true, volume: 0.6 }, { role: "narration", name: "Narration 1", duck: false }]));
  });
  it("reorders from the track menu", async () => {
    const { user } = await open(); await user.click(screen.getByRole("button", { name: "+ Video" })); await user.click(screen.getByRole("button", { name: "Options for Video 1" })); await user.click(screen.getByRole("menuitem", { name: "Move track up" }));
    await soon(() => expect(saved().tracks.map(row => row.name)).toEqual(["Video 2", "Audio 1", "Video 1"]));
  });
});

describe("effects and titles", () => {
  it("sets movement, colors, and a dissolve, and copies them", async () => {
    const { user } = await open(); await pick(user, /^second/); await user.selectOptions(screen.getByLabelText("Start with"), "dissolve"); await user.click(screen.getByRole("button", { name: "Effects" }));
    await user.selectOptions(screen.getByLabelText("Zoom or pan"), "zoom_in"); await user.selectOptions(screen.getByLabelText("Look"), "sepia"); fireEvent.change(screen.getByLabelText("Brightness"), { target: { value: "20" } }); await user.click(screen.getByRole("button", { name: "Copy" }));
    await pick(user, /^first/); await user.click(screen.getByRole("button", { name: "Paste" }));
    await soon(() => expect(saved().tracks[0].clips).toMatchObject([{ effects: { look: "sepia", brightness: 20, transition: "crossfade", move_to: { scale: 1.2 } } }, { crossfade_ms: 1000, effects: { transition: "dissolve", move_to: { scale: 1.2 } } }]));
    await user.click(screen.getByRole("button", { name: "Reset all" })); await soon(() => expect(saved().tracks[0].clips[0].effects).toEqual(NEUTRAL));
  });
  it("adds a title above the picture and edits its words, font, and years", async () => {
    const { user } = await open(); seek(1000); await user.click(screen.getByRole("button", { name: "Titles" })); await user.click(screen.getByRole("button", { name: /Historical timeline/ })); expect(position()).toContain("0:01.4 /");
    const text = screen.getByLabelText("Text"); await user.clear(text); expect(within(screen.getByLabelText("Timeline preview")).getByText("First World War")).toBeInTheDocument(); await user.type(text, "Partition"); await user.selectOptions(screen.getByLabelText("Font"), "Georgia");
    const to = screen.getByLabelText("Highlight to"); await user.clear(to); await user.type(to, "1890{Enter}"); expect(screen.getByRole("alert")).toHaveTextContent("inside the timeline"); await user.clear(to); await user.type(to, "1920{Enter}");
    const stage = screen.getByLabelText("Timeline preview"); expect(within(stage).getByText("Partition")).toBeInTheDocument(); expect(within(stage).getByText("1914 – 1920")).toBeInTheDocument();
    await soon(() => expect(saved().tracks.slice(-1)[0]).toMatchObject({ name: "Titles", clips: [{ kind: "text", text: "Partition", start_ms: 1000, text_style: { font: "Georgia", history: { to_year: 1920 } } }] }));
  });
  it("says when a font is not installed", async () => {
    const title = textClip("title"); stored.tracks[0].clips = [{ ...title, uid: "title", text_style: { ...title.text_style!, font: "Lost Font" } }]; const { user } = await open(); await pick(user, /^Documentary/); expect(screen.getByRole("option", { name: "Lost Font (not installed)" })).toBeInTheDocument();
  });
});

describe("maps and chapters", () => {
  it("builds a labelled map sequence and labels a place", async () => {
    const { user } = await open(); await user.click(screen.getByRole("button", { name: "Maps" })); await user.selectOptions(screen.getByLabelText("Between maps"), "dissolve"); await user.click(screen.getByRole("button", { name: "Add 2 maps as a sequence" }));
    await soon(() => expect(saved().tracks[0].clips.slice(2)).toMatchObject([{ geo_scene_id: 21, start_ms: 8000, crossfade_ms: 1000 }, { geo_scene_id: 22, start_ms: 14_000, crossfade_ms: 1000 }])); expect(saved().tracks.slice(-1)[0].clips.map(clip => clip.text)).toEqual(["Trade map", "Empire map"]);
    await user.selectOptions(screen.getAllByLabelText("Label a place at the playhead")[0], "Samarkand"); expect(item("Samarkand, 0:00.0 to 0:04.0")).toBeInTheDocument();
  });
  it("adds, renames, shows, and removes chapters", async () => {
    const { user } = await open(); seek(4000); await user.keyboard("m"); await user.click(screen.getByRole("button", { name: "Chapters" })); const title = screen.getByLabelText("Title"); await user.clear(title); await user.type(title, "Empires{Enter}");
    seek(0); await user.click(screen.getByRole("button", { name: "Go to chapter Empires" })); expect(position()).toContain("0:04.0 /"); await user.click(screen.getByRole("button", { name: "Add heading for Empires" })); expect(item("Empires, 0:04.0 to 0:08.0")).toBeInTheDocument();
    await soon(() => expect(saved().chapters).toMatchObject([{ title: "Empires", start_ms: 4000 }])); await user.click(screen.getByRole("button", { name: "Remove chapter Empires" })); expect(screen.queryByRole("button", { name: /Go to chapter/ })).toBeNull();
  });
});

describe("preview", () => {
  it("steps by frames and jumps between cuts", async () => {
    const { user } = await open(); await user.click(screen.getByRole("button", { name: "Next frame" })); await user.click(screen.getByRole("button", { name: "Next frame" })); expect(screen.getByText("Frame 2")).toBeInTheDocument();
    act(() => (document.activeElement as HTMLElement).blur()); await user.keyboard("{ArrowLeft}"); expect(screen.getByText("Frame 1")).toBeInTheDocument(); await user.keyboard("{ArrowDown}"); expect(position()).toContain("0:04.0 /"); await user.keyboard("{End}"); expect(position()).toContain("0:08.0 / 0:08.0"); await user.keyboard("{Home}"); expect(screen.getByText("Frame 0")).toBeInTheDocument();
  });
  it("shows placement, movement, color, and opacity at the playhead", async () => {
    stored.tracks[0].clips = [map("first", 0, 4000, { effects: { ...NEUTRAL, easing: "linear", opacity: 0.5, look: "sepia", move_to: { scale: 2, x: 10, y: 0 } } })]; await open(); seek(2000);
    const picture = within(screen.getByLabelText("Timeline preview")).getByAltText("first"), layer = picture.parentElement!; expect(layer.style.transform).toBe("translate(5%, 0%) scale(1.5)"); expect(layer.style.opacity).toBe("0.5"); expect(picture.style.filter).toContain("grade-first"); expect(layer.querySelector("feColorMatrix")!.getAttribute("values")).toMatch(/^0\.36156 0\.70748/);
  });
  it("draws a map with a moving camera live, and its picture until the map has loaded", async () => {
    const answer = invoke.getMockImplementation()!; let loaded: (value: unknown) => void = () => {};
    invoke.mockImplementation((command: string, args) => command === "production_sources" ? Promise.resolve({ storyboards: [], geo_scenes: [{ ...scene(21, "Trade map"), camera_ms: 4000 }] }) : command === "get_geo_scene" ? new Promise(resolve => { loaded = resolve; }) : answer(command, args));
    await open(); const stage = within(screen.getByLabelText("Timeline preview")); expect(stage.getByAltText("first")).toBeInTheDocument(); expect(invoke).toHaveBeenCalledWith("get_geo_scene", { projectId: 3, sceneId: 21 });
    await act(async () => loaded({ id: 21, name: "Trade map", center_lat: 0, center_lon: 0, zoom: 2, camera: { keyframes: [] }, overlays: [], markers: [], routes: [], regions: [], layers: [] })); expect(stage.getByRole("img", { name: "first" }).tagName).toBe("CANVAS");
  });
  it("admits that a dissolve is only approximated", async () => {
    stored.tracks[0].clips[1] = map("second", 4000, 4000, { crossfade_ms: 2000, effects: { ...NEUTRAL, transition: "dissolve" } }); await open(); expect(screen.queryByText(/shows this dissolve as a fade/)).toBeNull(); seek(4500);
    expect(screen.getByText(/shows this dissolve as a fade/)).toBeInTheDocument(); expect(Number(within(screen.getByLabelText("Timeline preview")).getByAltText("second").parentElement!.style.opacity)).toBeCloseTo(0.1875);
  });
  it("applies track volume and lowers music under narration", async () => {
    stored.tracks = [track("n1", "audio", "Voice", [makeClip({ kind: "asset", asset_id: 3, uid: "voice", label: "voice", start_ms: 2000, duration_ms: 3000 })], { role: "narration" }), track("m1", "audio", "Music", [makeClip({ kind: "asset", asset_id: 2, uid: "music", label: "music", start_ms: 0, duration_ms: 8000 })], { role: "music", duck: true, volume: 0.8 })];
    const { container } = await open(), music = () => container.querySelector<HTMLAudioElement>('audio[src*="/asset/2"]')!; seek(500); expect(music().volume).toBeCloseTo(0.8); seek(3000); expect(music().volume).toBeCloseTo(0.2);
  });
  it("leaves shortcuts alone while typing", async () => {
    const { user } = await open(); await pick(user, /^first/); seek(2000); const name = screen.getByLabelText("Name"); await user.click(name); await user.keyboard("sm "); expect(name).toHaveValue("Mainsm "); expect(screen.getAllByRole("listitem", { name: /^first/ })).toHaveLength(1);
  });
});
