import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { MediaAsset, ProductionSources, RenderJob, Timeline, TimelineContent } from "../../types/production";
import App from "../../App";
import { createClock } from "./clock";
import { MediaLibraryPage } from "./MediaLibrary";
import { ProductionWorkspace } from "./ProductionWorkspace";
import { makeClip } from "./timelineModel";

const { invoke } = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));
vi.mock("leaflet", () => ({ default: {} }));

const asset = (id: number, kind: MediaAsset["kind"], name: string, more: Partial<MediaAsset> = {}): MediaAsset => ({ id, project_id: 3, kind, name, size_bytes: 2048, duration_ms: kind === "image" || kind === "subtitle" ? null : 8000, width: null, height: null, has_audio: kind === "audio" || kind === "video", details: {}, available: true, has_thumbnail: false, created_at: "", ...more });
const sources: ProductionSources = {
  storyboards: [{ id: 1, title: "Silk Road", scenes: [
    { id: 11, scene_number: 1, title: "Opening", description: "", duration_seconds: 4, geo_scenes: [{ id: 21, name: "Trade map" }], narration: [{ id: 31, text: "Caravans crossed the desert.", estimated_duration_seconds: 3 }] },
    { id: 12, scene_number: 2, title: "Markets", description: "", duration_seconds: 6, geo_scenes: [], narration: [] }] }],
  geo_scenes: [{ id: 21, name: "Trade map", storyboard_scene_id: 11, markers: 2, routes: 1, regions: 0, places: ["Samarkand", "Kashgar"] }],
};
const track = (uid: string, kind: "visual" | "audio" | "subtitle", name: string, clips = [] as Timeline["tracks"][number]["clips"]) => ({ uid, kind, name, hidden: false, muted: false, locked: false, volume: 1, role: "standard" as const, duck: false, clips });
const job = (more: Partial<RenderJob> = {}): RenderJob => ({ id: 70, project_id: 3, timeline_id: 5, kind: "final", status: "running", stage: "Rendering video", progress: 40, settings: { width: 1280, height: 720, fps: 30, quality: "standard", start_ms: 0, duration_ms: 5000, timeline_name: "Main timeline" }, output: null, file_name: null, available: false, error: null, diagnostics: null, created_at: "", finished_at: null, ...more });

let stored: Timeline | null, assets: MediaAsset[], renders: RenderJob[], replies: Record<string, (args: Record<string, unknown>) => unknown>;
const calls = (command: string) => invoke.mock.calls.filter(call => call[0] === command).map(call => call[1]);
const lastSave = () => calls("save_production_timeline").slice(-1)[0]?.payload as TimelineContent & { revision: number };
const clips = () => lastSave().tracks.flatMap(item => item.clips);

beforeEach(() => {
  vi.restoreAllMocks(); invoke.mockReset();
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(); vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
  assets = [asset(1, "image", "map.png"), asset(2, "audio", "music.mp3"), asset(3, "subtitle", "urdu.srt")]; renders = [];
  stored = { id: 5, project_id: 3, name: "Main timeline", revision: 1, duration_ms: 0, issues: [], updated_at: "", chapters: [], subtitle_style: { font_size: 48, color: "#ffffff", background: "outline", background_color: "#000000", position: "bottom" }, export_settings: { resolution: "1080p", fps: 30, quality: "standard" }, tracks: [track("track-v1", "visual", "Video 1"), track("track-a1", "audio", "Audio 1"), track("track-s1", "subtitle", "Subtitles 1")] };
  replies = {
    get_project: () => ({ id: 3, name: "Silk Road film", aspect_ratio: "16:9" }), list_media_assets: () => assets, production_sources: () => sources,
    list_production_timelines: () => stored ? [{ id: stored.id, name: stored.name, updated_at: "" }] : [], get_production_timeline: () => stored, list_production_renders: () => renders,
    production_engine_status: () => ({ available: true, version: "9.0.2-full", missing: [], message: null }),
    save_production_timeline: ({ payload }) => { const { revision, ...content } = payload as TimelineContent & { revision: number }; stored = { ...stored!, ...content, revision: revision + 1 }; return stored; },
    create_production_timeline: ({ name }) => { stored = { id: 5, project_id: 3, name: name as string, revision: 1, duration_ms: 0, issues: [], updated_at: "", chapters: [], subtitle_style: { font_size: 48, color: "#ffffff", background: "outline", background_color: "#000000", position: "bottom" }, export_settings: { resolution: "1080p", fps: 30, quality: "standard" }, tracks: [track("track-v1", "visual", "Video 1")] }; return stored; },
    media_asset_cues: () => ({ cues: [{ start_ms: 500, end_ms: 1500, text: "خوش آمدید" }], adjusted: 0 }),
  };
  invoke.mockImplementation((command: string, args: Record<string, unknown>) => { try { const reply = replies[command]; return Promise.resolve(reply ? reply(args) : undefined); } catch (reason) { return Promise.reject(reason); } });
});

const show = (more: Partial<Parameters<typeof ProductionWorkspace>[0]> = {}) => { const onRender = vi.fn(); const view = render(<ProductionWorkspace projectId={3} render={null} onRender={onRender} onSelectProject={() => {}} onBack={() => {}} {...more} />); return { onRender, ...view }; };
const ready = async () => { await screen.findByRole("region", { name: "Production timeline" }); await act(async () => {}); /* The preview follows the clock from just after it appears. */ return userEvent.setup(); };
const withClips = (...items: Timeline["tracks"][number]["clips"]) => { stored!.tracks[0].clips = items; };
const still = (uid: string, start_ms: number, duration_ms: number, more = {}) => makeClip({ kind: "geo_scene", geo_scene_id: 21, uid, label: uid, start_ms, duration_ms, ...more });

describe("building a timeline", () => {
  it("creates the first timeline", async () => {
    stored = null; show();
    await userEvent.click(await screen.findByRole("button", { name: "Create timeline" }));
    await ready();
    expect(calls("create_production_timeline")).toEqual([{ projectId: 3, name: "Main timeline" }]);
  });
  it("adds media, maps, and scenes with narration, then saves every clip field", async () => {
    show(); const user = await ready();
    await user.click(screen.getAllByRole("button", { name: "Add to timeline" })[0]);
    await user.click(screen.getAllByRole("button", { name: "Add to timeline" })[1]);
    await user.click(screen.getByRole("button", { name: "Maps" })); await user.click(screen.getByRole("button", { name: "Add map Trade map" }));
    await user.click(screen.getByRole("button", { name: "Storyboard" })); await user.click(screen.getByRole("button", { name: "Add all 2" }));
    await waitFor(() => expect(clips()).toHaveLength(6), { timeout: 3000 });
    expect(lastSave().tracks[0].clips.map(item => [item.kind, item.start_ms])).toEqual([["asset", 0], ["geo_scene", 5000], ["storyboard_scene", 10_000], ["storyboard_scene", 14_000]]);
    expect(lastSave().tracks[1].clips).toMatchObject([{ asset_id: 2, start_ms: 0 }, { kind: "narration", narration_segment_id: 31, start_ms: 10_000, text: "Caravans crossed the desert." }]);
    expect(Object.keys(clips()[0])).toHaveLength(19);
    expect(await screen.findByText("All changes saved")).toBeInTheDocument();
  });
  it("moves, trims, undoes, and removes with the keyboard", async () => {
    withClips(still("clip-one-1", 0, 4000)); show(); const user = await ready();
    const item = screen.getByRole("listitem", { name: /clip-one-1/ }); act(() => item.focus());
    await user.keyboard("{Shift>}{ArrowRight}{/Shift}"); expect(screen.getByRole("listitem", { name: "clip-one-1, 0:01.0 to 0:05.0" })).toBeInTheDocument();
    await user.keyboard("{Alt>}{ArrowRight}{/Alt}"); expect(screen.getByRole("listitem", { name: "clip-one-1, 0:01.0 to 0:05.1" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo" })); expect(screen.getByRole("listitem", { name: "clip-one-1, 0:01.0 to 0:05.0" })).toBeInTheDocument();
    act(() => screen.getByRole("listitem", { name: /clip-one-1/ }).focus()); await user.keyboard("{Delete}"); expect(screen.queryByRole("listitem", { name: /clip-one-1/ })).toBeNull();
  });
  it("drags clips and trim handles", async () => {
    withClips(still("clip-one-1", 0, 4000)); show(); await ready();
    const item = screen.getByRole("listitem", { name: /clip-one-1/ });
    fireEvent.pointerDown(item, { clientX: 100, button: 0 }); fireEvent.pointerMove(item, { clientX: 200 }); fireEvent.pointerUp(item);
    expect(screen.getByRole("listitem", { name: "clip-one-1, 0:02.0 to 0:06.0" })).toBeInTheDocument();
    const handle = screen.getByTestId("trim-end-clip-one-1");
    fireEvent.pointerDown(handle, { clientX: 300, button: 0 }); fireEvent.pointerMove(handle, { clientX: 250 }); fireEvent.pointerUp(handle);
    expect(screen.getByRole("listitem", { name: "clip-one-1, 0:02.0 to 0:05.0" })).toBeInTheDocument();
    await waitFor(() => expect(clips()[0]).toMatchObject({ start_ms: 2000, duration_ms: 3000 }), { timeout: 3000 });
  });
  it("offers a crossfade only between touching clips", async () => {
    withClips(still("clip-one-1", 0, 2000), still("clip-two-2", 2000, 2000), still("clip-three", 5000, 2000)); show(); const user = await ready();
    await user.click(screen.getByRole("listitem", { name: /clip-three/ })); expect(screen.getByRole("option", { name: "Crossfade" })).toBeDisabled();
    await user.click(screen.getByRole("listitem", { name: /clip-two-2/ })); await user.selectOptions(screen.getByLabelText("Start with"), "crossfade"); await user.selectOptions(screen.getByLabelText("End with"), "fade");
    await waitFor(() => expect(clips()[1]).toMatchObject({ crossfade_ms: 1000, fade_in_ms: 0, fade_out_ms: 500 }), { timeout: 3000 });
  });
  it("hides, mutes, renames, and removes tracks", async () => {
    withClips(still("clip-one-1", 0, 2000)); const confirm = vi.spyOn(window, "confirm").mockReturnValue(false); show(); const user = await ready();
    await user.click(screen.getByRole("button", { name: "Hide Video 1" })); await user.click(screen.getByRole("button", { name: "Mute Audio 1" }));
    const name = screen.getByLabelText("Name of Audio 1"); await user.clear(name); await user.type(name, "Music{Enter}");
    await user.click(screen.getByRole("button", { name: "Remove Video 1" })); expect(confirm).toHaveBeenCalled(); expect(screen.getByLabelText("Video 1 track")).toBeInTheDocument();
    await waitFor(() => expect(lastSave().tracks).toMatchObject([{ hidden: true }, { muted: true, name: "Music" }, {}]), { timeout: 3000 });
  });
});

describe("subtitles", () => {
  it("imports, edits, and rejects blank text", async () => {
    show(); const user = await ready();
    await user.click(screen.getByRole("button", { name: "Import entries" }));
    expect(await screen.findByText("1 subtitle entry added.")).toBeInTheDocument();
    const text = screen.getByLabelText("Subtitle text"); expect(text).toHaveValue("خوش آمدید"); expect(text).toHaveAttribute("dir", "auto");
    await user.clear(text); await user.tab(); expect(screen.getByRole("alert")).toHaveTextContent("cannot be blank"); expect(text).toHaveValue("خوش آمدید");
    await user.click(screen.getByRole("button", { name: "Add subtitle at playhead" }));
    await user.selectOptions(screen.getByLabelText("Position"), "top");
    await waitFor(() => { expect(lastSave().tracks[2].clips.map(item => [item.text, item.start_ms])).toEqual([["New subtitle", 0], ["خوش آمدید", 500]]); expect(lastSave().subtitle_style.position).toBe("top"); }, { timeout: 3000 });
  });
});

describe("saving", () => {
  it("keeps the edit on screen when saving fails, then reloads on request", async () => {
    replies.save_production_timeline = () => { throw "This timeline was changed elsewhere."; }; show(); const user = await ready();
    await user.click(screen.getAllByRole("button", { name: "Add to timeline" })[0]);
    expect(await screen.findByText(/Changes not saved: This timeline was changed elsewhere/, {}, { timeout: 3000 })).toBeInTheDocument(); expect(screen.getByRole("listitem", { name: /map.png/ })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Discard and reload" })); await waitFor(() => expect(screen.queryByRole("listitem", { name: /map.png/ })).toBeNull());
  });
  it("sends later edits after the running save, with the new revision", async () => {
    const waiting: (() => void)[] = []; const save = replies.save_production_timeline;
    replies.save_production_timeline = args => new Promise(resolve => waiting.push(() => resolve(save(args)))); show(); const user = await ready();
    await user.click(screen.getAllByRole("button", { name: "Add to timeline" })[0]); await user.click(screen.getByRole("button", { name: "Save" })); expect(waiting).toHaveLength(1);
    await user.click(screen.getAllByRole("button", { name: "Add to timeline" })[0]); await act(async () => waiting[0]()); await waitFor(() => expect(waiting).toHaveLength(2), { timeout: 3000 });
    expect(calls("save_production_timeline").map(call => (call.payload as Timeline).revision)).toEqual([1, 2]); expect(clips()).toHaveLength(2); await act(async () => waiting[1]());
  });
  it("stores unsaved edits when leaving", async () => {
    const { unmount } = show(); const user = await ready(); await user.click(screen.getAllByRole("button", { name: "Add to timeline" })[0]); expect(calls("save_production_timeline")).toHaveLength(0); unmount(); expect(clips()).toHaveLength(1);
  });
});

describe("rendering", () => {
  it("saves first, then starts the render", async () => {
    replies.start_production_render = () => job(); const { onRender } = show(); const user = await ready();
    await user.click(screen.getAllByRole("button", { name: "Add to timeline" })[0]); await user.click(screen.getByRole("button", { name: "Export" })); await user.selectOptions(screen.getByLabelText("Resolution"), "720p"); await user.click(screen.getByRole("button", { name: "Render video" }));
    await waitFor(() => expect(onRender).toHaveBeenCalledWith(expect.objectContaining({ id: 70 })));
    const order = invoke.mock.calls.map(call => call[0]); expect(order.lastIndexOf("save_production_timeline")).toBeLessThan(order.indexOf("start_production_render")); expect(lastSave().export_settings.resolution).toBe("720p");
    expect(calls("start_production_render")).toEqual([{ projectId: 3, timelineId: 5, preview: false, startMs: null, endMs: null }]);
  });
  it("shows progress and cancels", async () => {
    withClips(still("clip-one-1", 0, 5000)); replies.cancel_production_render = () => job({ status: "cancelled" }); const { onRender } = show({ render: job() }); const user = await ready();
    await user.click(screen.getByRole("button", { name: "Export" })); expect(screen.getByRole("progressbar", { name: "Render progress" })).toHaveValue(40); expect(screen.getByRole("button", { name: "Rendering…" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Cancel render" })); await waitFor(() => expect(onRender).toHaveBeenCalledWith(expect.objectContaining({ status: "cancelled" })));
  });
  it("blocks rendering on errors and points to the clip", async () => {
    withClips(still("clip-one-1", 0, 5000)); stored!.issues = [{ severity: "error", code: "source_missing", message: "The map was removed.", clip_uid: "clip-one-1" }]; show(); const user = await ready();
    await user.click(screen.getByRole("button", { name: /^Export/ })); expect(screen.getByRole("button", { name: "Render video" })).toBeDisabled(); expect(screen.getByRole("button", { name: "Exact preview" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "The map was removed." })); expect(screen.getByRole("listitem", { name: /clip-one-1/ })).toHaveAttribute("aria-current", "true");
  });
  it("explains a missing FFmpeg and offers a retry after failure", async () => {
    withClips(still("clip-one-1", 0, 5000)); renders = [job({ status: "failed", error: "FFmpeg stopped.", diagnostics: "line 1" })]; replies.production_engine_status = () => ({ available: false, version: null, missing: ["ffmpeg"], message: "FFmpeg was not found." }); show(); const user = await ready();
    await user.click(screen.getByRole("button", { name: "Export" })); expect(await screen.findByText("FFmpeg was not found.")).toBeInTheDocument(); expect(screen.getByText("FFmpeg stopped.")).toBeInTheDocument(); expect(screen.getByRole("button", { name: "Render again" })).toBeDisabled();
    replies.production_engine_status = () => ({ available: true, version: "9.0", missing: [], message: null }); await user.click(screen.getByRole("button", { name: "Check again" })); await waitFor(() => expect(screen.getByRole("button", { name: "Render again" })).toBeEnabled());
  });
  it("announces a finished render on any page", async () => {
    withClips(still("clip-one-1", 0, 5000)); let done = false;
    Object.assign(replies, { list_projects: () => ({ items: [{ id: 3, name: "Silk Road film", topic: null }], total: 1, page: 1, page_size: 100, pages: 1 }), project_stats: () => ({ total: 1, draft: 1, in_progress: 0, completed: 0, recently_updated: [] }), backend_status: () => ({ state: "connected" }), start_production_render: () => job(), get_production_render: () => done ? job({ status: "completed", progress: 100, available: true }) : job() });
    render(<App />); const user = userEvent.setup();
    await user.click(within(screen.getByRole("navigation", { name: "Main navigation" })).getByRole("button", { name: /Create Video/ })); await user.click(await screen.findByRole("button", { name: /Silk Road film/ })); await ready();
    await user.click(screen.getByRole("button", { name: "Export" })); await user.click(screen.getByRole("button", { name: "Render video" })); await screen.findByRole("button", { name: "Cancel render" });
    await user.click(within(screen.getByRole("navigation", { name: "Main navigation" })).getByRole("button", { name: /Settings/ })); done = true;
    expect(await screen.findByText("“Main timeline” has finished rendering.", {}, { timeout: 4000 })).toBeInTheDocument();
  });
});

describe("media library", () => {
  it("reports files that could not be imported and keeps the good ones", async () => {
    replies.import_media_assets = () => ({ imported: [asset(9, "video", "clip.mp4")], failed: [{ name: "bad.png", message: "This file is damaged." }] });
    render(<MediaLibraryPage projectId={3} onSelectProject={() => {}} onBack={() => {}} />); await screen.findByText("map.png"); await userEvent.click(screen.getByRole("button", { name: "Import media" }));
    expect(await screen.findByText("clip.mp4")).toBeInTheDocument(); expect(screen.getByRole("alert")).toHaveTextContent("bad.png: This file is damaged.");
  });
  it("asks again before removing media a timeline uses", async () => {
    replies.delete_media_asset = ({ force }) => { if (!force) throw "“map.png” is used by 1 clip (HTTP 409)"; }; const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<MediaLibraryPage projectId={3} onSelectProject={() => {}} onBack={() => {}} />); await userEvent.click(await screen.findByRole("button", { name: "Remove map.png" }));
    await waitFor(() => expect(screen.queryByText("map.png")).toBeNull()); expect(confirm).toHaveBeenCalledTimes(2); expect(confirm.mock.calls[0][0]).toContain("original file is not affected"); expect(calls("delete_media_asset").map(call => call.force)).toEqual([false, true]);
  });
  it("marks missing files and plays only through the project's media address", async () => {
    assets = [asset(1, "image", "gone.png", { available: false }), asset(2, "audio", "music.mp3")]; const { container } = render(<MediaLibraryPage projectId={3} onSelectProject={() => {}} onBack={() => {}} />);
    expect(await screen.findByText(/File missing/)).toBeInTheDocument(); expect(screen.getByRole("button", { name: "Preview gone.png" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Preview music.mp3" })); expect(container.querySelector("audio")).toHaveAttribute("src", "http://gcmedia.localhost/3/asset/2?v=0");
  });
});

describe("live preview", () => {
  it("shows the real source and subtitle at the playhead", async () => {
    withClips(makeClip({ kind: "asset", asset_id: 1, uid: "clip-pic-1", label: "map.png", start_ms: 0, duration_ms: 3000 })); stored!.tracks[2].clips = [makeClip({ kind: "subtitle", uid: "clip-sub-1", text: "سلام", start_ms: 0, duration_ms: 1000 })]; show(); await ready();
    const stage = screen.getByLabelText("Timeline preview"); expect(within(stage).getByAltText("map.png")).toHaveAttribute("src", "http://gcmedia.localhost/3/asset/1?v=0"); expect(within(stage).getByText("سلام")).toHaveAttribute("dir", "auto");
    fireEvent.pointerDown(screen.getByTestId("ruler"), { clientX: 248, buttons: 1 }); expect(within(stage).queryByText("سلام")).toBeNull(); expect(screen.getByLabelText("Playhead position")).toHaveTextContent("0:02.0 / 0:03.0");
    fireEvent.pointerDown(screen.getByTestId("ruler"), { clientX: 900, buttons: 1 }); expect(screen.getByLabelText("Playhead position")).toHaveTextContent("0:03.0 / 0:03.0"); expect(within(stage).getByAltText("map.png")).toBeInTheDocument();
  });
  it("runs the clock to the end and stops", async () => {
    const clock = createClock(); clock.setDuration(60); clock.play(); expect(clock.playing()).toBe(true); await waitFor(() => expect(clock.playing()).toBe(false)); expect(clock.time()).toBe(60); clock.seek(999); expect(clock.time()).toBe(60); clock.setDuration(10); expect(clock.time()).toBe(10);
  });
});
