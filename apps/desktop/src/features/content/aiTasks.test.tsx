import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AiTask, Claim, ResearchSession, Scene, Storyboard } from "../../types/content";
import { ContentWorkspace } from "./ContentWorkspace";

const { invoke } = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

const GEMINI = { search_provider: "none", search_endpoint: "", search_available: false, ai_provider: "gemini", ai_endpoint: "", ai_model: "", ai_available: true, credentials_store: "Windows Credential Manager" };
const section = { id: 1, section_key: "hook", title: "Hook", content: "It fell in 1453.", approved: false, position: 0 };
const script = (id: number) => ({ id, project_id: 4, research_session_id: 10, title: `Script ${id}`, updated_at: "", sections: [section] });
const session = (more: Partial<ResearchSession> = {}): ResearchSession => ({ id: 10, project_id: 4, topic: "Constantinople", configuration: {}, status: "completed", progress: null, error: null, overview: "It fell.", perspectives: [], events: [], basis: "sources", unread_links: [], note: null, created_at: "", completed_at: "", ...more });
const claim: Claim = { id: 30, session_id: 10, text: "It fell on 29 May 1453.", category: "fact", verification_status: "unverified", confidence: null, reviewer_notes: null, uncertainty: "The calendar differs.", sources: [] };
const task = (more: Partial<AiTask>): AiTask => ({ id: 1, project_id: 4, task: "script", status: "running", model: null, model_name: null, inputs: {}, result: null, error_code: null, message: null, created_at: "2026-12-30T10:00:00Z", finished_at: null, ...more });
const scene: Scene = { id: 60, scene_number: 1, title: "The march", script_section_key: "hook", narration_text: "", description: "", duration_seconds: 9, visual_direction: "", historical_events: [], geographic_references: [], claim_ids: [], source_ids: [], transition_suggestion: null, map_plan: { places: [{ name: "Edirne", latitude: 41.7, longitude: 26.6, note: "" }, { name: "Constantinople", latitude: 41, longitude: 29, note: "" }], route: true, instructions: "Show the march.", camera: "migration_route" } };

let tasks: AiTask[], sessions: ResearchSession[], boards: Storyboard[], answers: Record<string, (args: any) => unknown>;
const sent = (command: string) => invoke.mock.calls.filter(call => call[0] === command).slice(-1)[0]?.[1];
const open = async (tab?: string) => {
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  render(<ContentWorkspace projectId={4} onBack={() => {}} />);
  await screen.findByRole("button", { name: "Research" });
  if (tab) await user.click(screen.getByRole("button", { name: tab }));
  return user;
};
const nextPoll = () => act(() => vi.advanceTimersByTimeAsync(2600));

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  tasks = []; sessions = [session()]; boards = []; answers = {};
  invoke.mockReset();
  invoke.mockImplementation(async (command: string, args: any) => {
    const usual: Record<string, () => unknown> = {
      get_project: () => ({ id: 4, name: "Byzantium", topic: "Constantinople", language: "en", visual_style: "cinematic", aspect_ratio: "16:9" }), provider_status: () => GEMINI,
      project_research_sessions: () => sessions, research_status: () => sessions.find(row => row.id === args.sessionId), research_sources: () => [], research_claims: () => [claim], fact_check_results: () => [],
      project_scripts: () => [script(50)], get_script: () => script(args.scriptId), script_versions: () => [], script_storyboards: () => boards, storyboard_narration: () => [], list_ai_tasks: () => tasks,
      start_ai_task: () => { const row = task({ task: args.payload.task, inputs: args.payload }); tasks = [row, ...tasks]; return row; },
      cancel_ai_task: () => { tasks = [task({ status: "cancelled" })]; return tasks[0]; }, delete_ai_task: () => { tasks = []; },
    };
    const answer = answers[command] ?? usual[command];
    if (!answer) throw new Error(`Unexpected command ${command}`);
    return answer(args);
  });
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

describe("research with Gemini", () => {
  it("needs only one key, warns when there are no links, and sends the links it is given", async () => {
    answers.start_research = () => { sessions = [session({ id: 11, status: "running" })]; return sessions[0]; };
    const user = await open();
    expect(screen.getByText("AI · Google Gemini")).toBeInTheDocument(); expect(screen.getByText("Optional")).toBeInTheDocument();
    expect(screen.getByText(/Gemini writes from general knowledge/)).toBeInTheDocument();
    await user.click(screen.getByLabelText(/Pages to read/)); await user.paste("https://a.example/one\n\n https://b.example/two ");
    expect(screen.queryByText(/Gemini writes from general knowledge/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Start research" }));
    await waitFor(() => expect(sent("start_research")).toMatchObject({ projectId: 4, sourceUrls: ["https://a.example/one", "https://b.example/two"] }));
  });
  it("shows the chronology, unread links, and a warning about missing sources", async () => {
    sessions = [session({ basis: "general_knowledge", events: [{ date: "1453", title: "The city falls", description: "", uncertain: true, source_urls: [] }], unread_links: [{ url: "https://walled.example/x", reason: "It is behind a paywall" }] })];
    await open();
    expect(await screen.findByText(/without sources. Treat every claim as unchecked/)).toBeInTheDocument();
    expect(within(screen.getByText("The city falls").closest("li")!).getByText("Uncertain")).toBeInTheDocument();
    expect(screen.getByText(/walled.example\/x · It is behind a paywall/)).toBeInTheDocument();
  });
  it("can be cancelled", async () => {
    sessions = [session({ status: "running" })]; answers.cancel_research = () => { sessions = [session({ status: "failed", error: "You cancelled this research." })]; return sessions[0]; };
    const user = await open(); await user.click(await screen.findByRole("button", { name: "Cancel research" }));
    expect(sent("cancel_research")).toEqual({ sessionId: 10 }); expect(await screen.findByText("Research stopped")).toBeInTheDocument();
  });
  it("asks for a Gemini key when there is none", async () => {
    answers.provider_status = () => ({ ...GEMINI, ai_available: false }); await open(); expect(screen.getByText(/Add a Google Gemini key in Settings. The same key is used/)).toBeInTheDocument();
  });
});

describe("text tasks", () => {
  it("writes a script in the chosen style in the background and then opens it", async () => {
    const user = await open("Script"); await user.selectOptions(screen.getByLabelText("Style"), "investigative"); await user.click(screen.getByRole("button", { name: "Generate script" }));
    expect(sent("start_ai_task")).toEqual({ projectId: 4, payload: { task: "script", research_session_id: 10, audience: "general audience", narrative_structure: "investigative" } });
    expect(await screen.findByText(/Writing the script/)).toBeInTheDocument(); expect(screen.getByRole("button", { name: "Generating…" })).toBeDisabled();
    tasks = [task({ status: "completed", result: { script_id: 51 }, message: "Gemini Carbon was not available, so Gemini Helium was used." })]; await nextPoll();
    expect(await screen.findByText("Script generated and saved.")).toBeInTheDocument(); expect(screen.getByLabelText("Saved scripts")).toHaveValue("51"); expect(screen.getByText(/so Gemini Helium was used/)).toBeInTheDocument();
  });
  it("does not replace a script that is being edited", async () => {
    tasks = [task({})]; const user = await open("Script"); await user.type(await screen.findByLabelText("Hook script text"), " More.");
    tasks = [task({ status: "completed", result: { script_id: 51 } })]; await nextPoll();
    expect(await screen.findByText(/Script #51 is ready under/)).toBeInTheDocument(); expect(screen.getByLabelText("Hook script text")).toHaveValue("It fell in 1453. More.");
  });
  it("continues to show running work after reopening, and explains a failure", async () => {
    tasks = [task({})]; const user = await open("Script"); expect(await screen.findByText(/Writing the script/)).toBeInTheDocument();
    tasks = [task({ status: "failed", error_code: "rate_limited", message: "Google Gemini is limiting requests." })]; await nextPoll();
    expect(await screen.findByText("The last script failed: Google Gemini is limiting requests.")).toBeInTheDocument(); expect(user).toBeDefined(); expect(screen.getByRole("button", { name: "Generate script" })).toBeEnabled();
  });
  it("cancels", async () => {
    tasks = [task({})]; const user = await open("Script"); await user.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(sent("cancel_ai_task")).toEqual({ projectId: 4, taskId: 1 }); await waitFor(() => expect(screen.queryByText(/Writing the script/)).not.toBeInTheDocument());
  });
  it("shows the refusal when a task cannot start", async () => {
    answers.start_ai_task = () => { throw "This is already being generated for this project."; }; const user = await open("Script"); await user.click(screen.getByRole("button", { name: "Generate script" })); expect(await screen.findByRole("alert")).toHaveTextContent("already being generated");
  });
});

describe("reports", () => {
  it("separates what claims say from interpretation", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    tasks = [task({ task: "analysis", status: "completed", model_name: "Gemini Helium", inputs: { research_session_id: 10 }, result: { title: "The straits", summary: "Summary text", context: "", interpretations: ["One reading"], open_questions: ["Why then?"], developments: [{ title: "Conquest", period: "1453", description: "", basis: "fact", claim_ids: [30] }], relationships: [{ cause: "Siege", effect: "Fall", explanation: "", basis: "interpretation", claim_ids: [] }] } })];
    const user = await open("Analysis"); expect(await screen.findByText("Summary text")).toBeInTheDocument();
    expect(within(screen.getByText("1453 · Conquest").closest("div")!).getByText("From your claims")).toBeInTheDocument(); expect(within(screen.getByText("Siege → Fall").closest("div")!).getByText("Interpretation")).toBeInTheDocument();
    expect(await screen.findByText("Claim 30: It fell on 29 May 1453. (not reviewed)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete report" })); expect(sent("delete_ai_task")).toEqual({ projectId: 4, taskId: 1 }); expect(await screen.findByText("No analysis yet")).toBeInTheDocument();
  });
  it("lists statements that need a look before those that match", async () => {
    const finding = { explanation: "", claim_ids: [], source_ids: [], section_key: "hook" };
    tasks = [task({ task: "fact_check", status: "completed", model_name: "Gemini Helium", inputs: { script_id: 50 }, result: { summary: "Checked", findings: [{ ...finding, quote: "Fine", verdict: "supported" }, { ...finding, quote: "Wrong", verdict: "contradicted" }, { ...finding, quote: "Gone", verdict: "unsupported", section_key: null }] } })];
    const user = await open("Fact-check"); expect(await screen.findByText("2 statements to look at")).toBeInTheDocument();
    expect([...document.querySelectorAll("blockquote")].map(quote => quote.textContent)).toEqual(["Wrong", "Gone", "Fine"]); expect(screen.getByText("Not found word for word in the script")).toBeInTheDocument(); expect(await screen.findByText("The calendar differs.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Check script" })); expect(sent("start_ai_task")).toEqual({ projectId: 4, payload: { task: "fact_check", script_id: 50 } });
  });
  it("creates a map from a scene's suggestion", async () => {
    boards = [{ id: 70, script_id: 50, title: "Board", description: null, schema_version: "1.1", scenes: [scene] }]; answers.create_scene_map = () => ({ id: 5, name: "The march" });
    const user = await open("Storyboard"); expect(await screen.findByText("Edirne → Constantinople · camera: migration route")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Create map" })); expect(sent("create_scene_map")).toEqual({ projectId: 4, sceneId: 60 }); expect(await screen.findByText(/Map “The march” created/)).toBeInTheDocument();
  });
});
