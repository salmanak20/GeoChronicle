import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Scene } from "../../types/geo";
import { CameraEditor } from "./CameraEditor";

const { invoke } = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

const scene: Scene = { id: 7, name: "Trade", storyboard_scene_id: null, center_lat: 20, center_lon: 0, zoom: 2, bearing: 0, pitch: 0, camera: null, overlays: [], markers: [], routes: [], regions: [], layers: [] };
const frame = (time_ms: number, zoom: number) => ({ time_ms, lat: 40, lon: 60, zoom, bearing: 0, easing: "smooth" as const, path: "fly" as const });
const presets = {
  built_in: [{ id: "country_focus", name: "Country Focus", description: "Closes in on a country.", needs: "country", duration_ms: 7000 }, { id: "historical_migration_route", name: "Historical Migration Route", description: "Follows a route.", needs: "route", duration_ms: 12_000 }],
  saved: [{ id: 4, name: "Slow push", camera: { keyframes: [frame(0, 2), frame(5000, 4)] }, duration_ms: 5000 }], countries: ["Iran", "Pakistan"],
};
let position = { lat: 30, lon: 65, zoom: 4 };
const open = (row: Scene = scene) => { const saved = vi.fn(), shown = vi.fn(); render(<CameraEditor projectId={3} scene={row} aspectRatio="16:9" mapView={() => position} onShowView={shown} onSaved={saved} />); return { user: userEvent.setup(), saved, shown }; };
const sent = (command: string) => invoke.mock.calls.filter(call => call[0] === command).slice(-1)[0]?.[1];

beforeEach(() => {
  vi.restoreAllMocks(); invoke.mockReset(); position = { lat: 30, lon: 65, zoom: 4 };
  invoke.mockImplementation((command: string, args) => Promise.resolve(({
    list_camera_presets: () => presets, list_media_assets: () => [{ id: 5, kind: "image", name: "caravan.png", available: true }, { id: 6, kind: "audio", name: "wind.mp3", available: true }],
    build_camera: () => ({ keyframes: [frame(0, 2), frame(7000, 5)] }), build_saved_camera: () => presets.saved[0].camera, update_geo_scene: () => ({ ...scene, ...args.payload }),
  } as Record<string, () => unknown>)[command]?.()));
});

describe("camera editor", () => {
  it("builds a move from map views, edits it, and saves it with the map", async () => {
    const { user, saved, shown } = open(); await screen.findByRole("option", { name: "Country Focus" });
    expect(screen.getByRole("button", { name: "Play" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Add current map view" })); position = { lat: 34, lon: 425, zoom: 6 }; await user.click(screen.getByRole("button", { name: "Add current map view" }));
    expect(screen.getByLabelText("Longitude of keyframe 2")).toHaveValue(65);
    const time = screen.getByLabelText("Time of keyframe 2"); await user.clear(time); await user.type(time, "4.5{Enter}");
    await user.selectOptions(screen.getByLabelText("Travel to keyframe 2"), "fly"); await user.selectOptions(screen.getByLabelText("Pace to keyframe 2"), "linear");
    const turn = screen.getByLabelText("Rotation of keyframe 2"); await user.clear(turn); await user.type(turn, "30{Enter}");
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument(); await user.click(screen.getByRole("button", { name: "Show keyframe 1 on the map" })); expect(shown).toHaveBeenCalledWith(expect.objectContaining({ lat: 30, lon: 65, zoom: 4 }));
    await user.click(screen.getByRole("button", { name: "Save camera" }));
    await waitFor(() => expect(sent("update_geo_scene")).toEqual({ projectId: 3, sceneId: 7, payload: { overlays: [], camera: { keyframes: [{ time_ms: 0, lat: 30, lon: 65, zoom: 4, bearing: 0, easing: "smooth", path: "direct" }, { time_ms: 4500, lat: 34, lon: 65, zoom: 6, bearing: 30, easing: "linear", path: "fly" }] } } }));
    expect(saved).toHaveBeenCalled();
  });
  it("applies a preset only when its target is known", async () => {
    const { user } = open(); const apply = screen.getByRole("button", { name: "Apply preset" }); await screen.findByRole("option", { name: "Country Focus" }); expect(apply).toBeDisabled();
    await user.type(screen.getByLabelText("Country"), "Pakistan"); await user.click(apply); await waitFor(() => expect(sent("build_camera")).toEqual({ projectId: 3, sceneId: 7, payload: { preset: "country_focus", duration_ms: 7000, country: "Pakistan" } }));
    expect(await screen.findByLabelText("Zoom of keyframe 2")).toHaveValue(5); await user.selectOptions(screen.getByLabelText("Movement"), "historical_migration_route"); expect(screen.getByText(/needs a route first/)).toBeInTheDocument(); expect(apply).toBeDisabled();
  });
  it("asks before a preset replaces keyframes, and keeps them when declined", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false), { user } = open({ ...scene, camera: { keyframes: [frame(0, 3), frame(2000, 4)] } }); await screen.findByRole("option", { name: "Country Focus" });
    await user.type(screen.getByLabelText("Country"), "Iran"); await user.click(screen.getByRole("button", { name: "Apply preset" })); await waitFor(() => expect(confirm).toHaveBeenCalled()); expect(sent("build_camera")).toBeUndefined(); expect(screen.getByLabelText("Zoom of keyframe 2")).toHaveValue(4);
  });
  it("reuses and stores cameras", async () => {
    const { user } = open(); await user.selectOptions(await screen.findByLabelText("Saved camera"), "4"); await user.click(screen.getByRole("button", { name: "Apply" })); await waitFor(() => expect(sent("build_saved_camera")).toEqual({ projectId: 3, sceneId: 7, presetId: 4, recentre: true }));
    await user.type(await screen.findByLabelText("Camera preset name"), "Push in"); await user.click(screen.getByRole("button", { name: "Save preset" })); await waitFor(() => expect(sent("save_camera_preset")).toEqual({ name: "Push in", camera: presets.saved[0].camera }));
  });
  it("changes the length, removes keyframes, and refuses impossible ones", async () => {
    const { user } = open({ ...scene, camera: { keyframes: [frame(0, 3), frame(2000, 4), frame(4000, 5)] } });
    const length = screen.getByLabelText("Whole move (seconds)"); await user.clear(length); await user.type(length, "8{Enter}"); expect(screen.getByLabelText("Time of keyframe 2")).toHaveValue(4);
    const latitude = screen.getByLabelText("Latitude of keyframe 2"); await user.clear(latitude); await user.type(latitude, "95{Enter}"); expect(screen.getByRole("alert")).toHaveTextContent("Latitude goes from"); expect(screen.getByRole("button", { name: "Save camera" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Remove keyframe 2" })); expect(screen.queryByRole("alert")).toBeNull(); await user.click(screen.getByRole("button", { name: "Discard" })); expect(screen.getByLabelText("Time of keyframe 3")).toHaveValue(4);
  });
  it("pins pictures to places", async () => {
    const { user } = open(), add = screen.getByLabelText("Add a picture to the map"); await waitFor(() => expect(add).toBeEnabled()); expect(within(add).queryByText("wind.mp3")).toBeNull();
    await user.selectOptions(add, "5"); await user.click(screen.getByRole("button", { name: "Save camera" })); await waitFor(() => expect(sent("update_geo_scene").payload).toMatchObject({ camera: null, overlays: [{ asset_id: 5, lat: 30, lon: 65, width: 18, opacity: 1, visible: true }] }));
  });
  it("shows why saving failed and keeps the draft", async () => {
    const answer = invoke.getMockImplementation()!; invoke.mockImplementation((command: string, args) => command === "update_geo_scene" ? Promise.reject("The map was deleted.") : answer(command, args));
    const { user } = open(); await user.click(screen.getByRole("button", { name: "Add current map view" })); await user.click(screen.getByRole("button", { name: "Save camera" })); expect(await screen.findByRole("alert")).toHaveTextContent("The map was deleted."); expect(screen.getByLabelText("Zoom of keyframe 1")).toBeInTheDocument();
  });
});
