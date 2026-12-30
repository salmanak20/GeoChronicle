import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { AiModel, AiOverview, GenerationJob } from "../../types/studio";
import { AiStudio } from "./AiStudio";

const { invoke } = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

const model = (id: string, kind: AiModel["kind"], more: Partial<AiModel> = {}): AiModel => ({ id, label: id, kind, description: `About ${id}`, aspects: [], resolutions: [], durations: [], qualities: [], max_count: 1, max_prompt: 1000, negative_prompt: false, image_input: false, image_aspects: [], audio_option: false, speed: null, style: false, voice_settings: false, language: false, ...more });
const provider = (id: string, name: string, models: AiModel[], ready = true) => ({ id, name, key_url: `https://${id}.example/keys`, docs_url: "", models, credential: id, enabled: true, has_key: ready, status: ready ? "ready" as const : "no_key" as const, problem: null, last_check: null });
const job = (id: number, more: Partial<GenerationJob> = {}): GenerationJob => ({ id, project_id: 3, kind: "image", provider: "alpha", provider_name: "Alpha", model: "painter", model_name: "Painter", status: "completed", stage: "Finished", progress: 100, request: { prompt: "A desert caravan" }, error_code: null, error: null, created_at: "2026-12-30T10:00:00Z", finished_at: null, files: [], ...more });
const file = (id: number, more = {}) => ({ id, kind: "image" as const, asset_id: null, size_bytes: 5000, duration_ms: null, width: 1024, height: 768, has_audio: false, available: true, ...more });

let overview: AiOverview, jobs: GenerationJob[], timeline: Record<string, unknown>;
const sent = (command: string) => invoke.mock.calls.filter(call => call[0] === command).slice(-1)[0]?.[1];
const open = async () => { const settings = vi.fn(); render(<AiStudio projectId={3} onSelectProject={() => {}} onBack={() => {}} onOpenSettings={settings} />); await screen.findByRole("heading", { name: "Results" }); return { user: userEvent.setup(), settings }; };

beforeEach(() => {
  vi.restoreAllMocks(); invoke.mockReset(); jobs = [];
  overview = { providers: [
    provider("alpha", "Alpha", [model("painter", "image", { aspects: ["1:1", "16:9"], resolutions: ["1K", "2K"], max_count: 4, negative_prompt: true }), model("speaker", "speech", { speed: [0.7, 1.2], voice_settings: true, language: true })]),
    provider("beta", "Beta", [model("filmer", "video", { aspects: ["16:9", "9:16"], durations: [4, 8], image_input: true, image_aspects: ["9:16"], audio_option: true })], false),
  ], defaults: { image: null, video: null, speech: null }, credential_store: "Windows Credential Manager", credential_store_problem: null, research_key: false };
  timeline = { id: 5, name: "Main", revision: 2, subtitle_style: {}, export_settings: {}, chapters: [], tracks: [{ uid: "n", kind: "audio", name: "Narration", role: "narration", locked: false, clips: [{ uid: "c", kind: "narration", narration_segment_id: 31, asset_id: null, start_ms: 1000, duration_ms: 3000, source_in_ms: 0 }] }] };
  invoke.mockImplementation((command: string, args) => Promise.resolve(({
    ai_providers: () => overview, get_project: () => ({ id: 3, name: "Silk Road", aspect_ratio: "16:9", language: "en" }), list_media_assets: () => [{ id: 9, kind: "image", name: "city.png", available: true }],
    production_sources: () => ({ geo_scenes: [], storyboards: [{ id: 1, scenes: [{ id: 11, scene_number: 1, title: "Opening", narration: [{ id: 31, text: "Caravans crossed the desert." }] }] }] }), list_generations: () => jobs, ai_voices: () => [{ id: "v1", name: "Ada", description: "Calm", language: "en" }],
    create_generation: () => job(50, { kind: args.payload.kind, status: "queued", stage: "Waiting", progress: null, request: args.payload }), cancel_generation: () => job(50, { status: "cancelled" }), retry_generation: () => job(51, { status: "queued", progress: null }),
    import_generated_file: () => ({ id: 70 + args.fileId, kind: "audio", name: "speech.wav", duration_ms: 4200, available: true }), export_generated_file: () => true, list_production_timelines: () => [{ id: 5, name: "Main" }], get_production_timeline: () => timeline, save_production_timeline: () => timeline,
  } as Record<string, () => unknown>)[command]?.()));
});

describe("AI Studio", () => {
  it("sends only what the model accepts, and shows the job", async () => {
    const { user } = await open(); expect(screen.getByLabelText("Aspect ratio")).toHaveValue("16:9"); await user.click(screen.getByRole("button", { name: "Generate picture" })); expect(screen.getByRole("alert")).toHaveTextContent("Describe the picture first."); expect(sent("create_generation")).toBeUndefined();
    await user.type(screen.getByLabelText("Prompt"), "A caravan"); await user.type(screen.getByLabelText(/negative prompt/), "text"); await user.selectOptions(screen.getByLabelText("How many"), "3"); await user.click(screen.getByRole("button", { name: "Generate picture" }));
    await waitFor(() => expect(sent("create_generation")).toEqual({ projectId: 3, payload: { kind: "image", provider: "alpha", model: "painter", prompt: "A caravan", aspect: "16:9", resolution: "1K", quality: null, negative_prompt: "text", count: 3 } }));
    const card = await screen.findByRole("article", { name: /Waiting: A caravan/ }); expect(within(card).getByRole("progressbar")).not.toHaveAttribute("value"); await user.click(within(card).getByRole("button", { name: "Cancel" })); await waitFor(() => expect(sent("cancel_generation")).toEqual({ projectId: 3, jobId: 50 })); expect(await screen.findByRole("article", { name: /Cancelled/ })).toBeInTheDocument();
  });
  it("points to settings when the provider has no key", async () => {
    const { user, settings } = await open(); await user.click(screen.getByRole("button", { name: /^Video/ })); expect(screen.getByText(/Beta: No API key/)).toBeInTheDocument(); expect(screen.getByRole("button", { name: "Generate video" })).toBeDisabled(); await user.click(screen.getByRole("button", { name: "Open settings" })); expect(settings).toHaveBeenCalled();
  });
  it("offers the shapes a start picture allows", async () => {
    overview.providers[1] = { ...overview.providers[1], status: "ready", has_key: true }; const { user } = await open(); await user.click(screen.getByRole("button", { name: /^Video/ })); await user.type(screen.getByLabelText("Prompt"), "Pan"); await user.selectOptions(screen.getByLabelText("Start from a picture"), "9");
    await user.click(screen.getByRole("checkbox", { name: /Generate sound/ })); await user.click(screen.getByRole("button", { name: "Generate video" })); await waitFor(() => expect(sent("create_generation").payload).toMatchObject({ kind: "video", aspect: "9:16", duration: 8, audio: true, image_asset_id: 9 }));
  });
  it("speaks a storyboard narration and puts it on its narration clip", async () => {
    jobs = [job(60, { kind: "speech", request: { prompt: "Caravans crossed the desert.", narration_segment_id: 31, voice_name: "Ada" }, files: [file(8, { kind: "audio", width: null, height: null, duration_ms: 4200 })] })];
    const { user } = await open(); await user.click(screen.getByRole("button", { name: /^Narration/ })); await user.selectOptions(screen.getByLabelText("Text from the storyboard"), "31"); expect(screen.getByLabelText("Script")).toHaveValue("Caravans crossed the desert."); await screen.findByRole("option", { name: "Ada · Calm" });
    await user.click(screen.getByRole("button", { name: "Generate narration" })); await waitFor(() => expect(sent("create_generation").payload).toMatchObject({ kind: "speech", voice: "v1", voice_name: "Ada", narration_segment_id: 31, speed: 1 }));
    await user.click(screen.getByRole("button", { name: "Add to narration track" })); await waitFor(() => expect(sent("save_production_timeline")).toMatchObject({ timelineId: 5, payload: { revision: 2, tracks: [{ clips: [{ uid: "c", narration_segment_id: 31, asset_id: 78, start_ms: 1000, duration_ms: 4200 }] }] } }));
  });
  it("imports the pictures that were chosen", async () => {
    jobs = [job(61, { files: [file(1), file(2), file(3, { asset_id: 40 })] })]; const { user } = await open(); expect(screen.getAllByText("In media library")).toHaveLength(1); for (const box of screen.getAllByRole("checkbox", { name: "Select" })) await user.click(box);
    await user.click(screen.getByRole("button", { name: "Import 2 selected" })); expect(await screen.findByText("2 imported into the media library.")).toBeInTheDocument(); expect(invoke.mock.calls.filter(call => call[0] === "import_generated_file").map(call => call[1].fileId)).toEqual([1, 2]); expect(screen.getAllByText("In media library")).toHaveLength(3);
  });
  it("shows a failure as the provider reported it and can try again", async () => {
    jobs = [job(62, { status: "failed", error: "Alpha refused this request.", error_code: "rejected" })]; const { user } = await open(); const card = screen.getByRole("article", { name: /Failed/ }); expect(card).toHaveTextContent("Alpha refused this request."); expect(within(card).queryByRole("img")).toBeNull(); await user.click(within(card).getByRole("button", { name: "Try again" })); expect(await screen.findByRole("article", { name: /Waiting/ })).toBeInTheDocument();
  });
});
