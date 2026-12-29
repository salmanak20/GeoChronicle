import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Scene, Storyboard } from "../../types/content";
import { ContentWorkspace } from "./ContentWorkspace";

const { invoke } = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

const noProviders = { search_provider: "none", search_endpoint: "https://api.tavily.com/search", search_available: false, ai_provider: "none", ai_endpoint: "https://api.openai.com/v1/chat/completions", ai_model: "gpt-4o-mini", ai_available: false, credentials_store: "Windows Credential Manager" };
const script = { id: 50, project_id: 4, research_session_id: null, title: "Story script", updated_at: "2026-12-01T10:00:00Z", sections: [] };
const sceneRow = (id: number, title: string): Scene => ({ id, scene_number: 1, title, script_section_key: null, narration_text: "", description: "", duration_seconds: 20, visual_direction: "", historical_events: [], geographic_references: [], claim_ids: [], source_ids: [], transition_suggestion: null });
const boardRow = (id: number, title: string | null, scenes: Scene[] = []): Storyboard => ({ id, script_id: 50, title, description: null, schema_version: "1.1", scenes });

let scripts: typeof script[];
let boards: Storyboard[];
let overrides: Record<string, (args: any) => unknown>;

beforeEach(() => {
  scripts = [script]; boards = []; overrides = {};
  invoke.mockReset();
  invoke.mockImplementation(async (command: string, args: any) => {
    if (overrides[command]) return overrides[command](args);
    switch (command) {
      case "get_project": return { id: 4, name: "Story", topic: null, description: null, status: "draft", target_duration_seconds: 300, aspect_ratio: "16:9", language: "en", visual_style: "cinematic", created_at: "", updated_at: "" };
      case "provider_status": return noProviders;
      case "project_research_sessions": case "script_versions": case "storyboard_narration": return [];
      case "project_scripts": return scripts;
      case "get_script": return script;
      case "script_storyboards": return boards;
      case "create_manual_storyboard": { const board = { ...boardRow(70, args.title), description: args.description }; boards = [board, ...boards]; scripts = [script]; return board; }
      case "update_storyboard": return { ...boards.find(board => board.id === args.storyboardId)!, title: args.title, description: args.description };
      case "create_storyboard_scene": return { ...sceneRow(60, args.title), narration_text: args.narrationText, description: args.description };
      case "update_storyboard_scene": return { ...sceneRow(args.sceneId, ""), ...args.payload };
      default: throw new Error(`Unexpected command ${command}`);
    }
  });
});

async function openStoryboardTab() {
  const user = userEvent.setup();
  render(<ContentWorkspace projectId={4} onBack={vi.fn()} />);
  await user.click(await screen.findByRole("button", { name: "Storyboard" }));
  return user;
}

describe("manual storyboards without AI credentials", () => {
  it("creates a storyboard and its first scene in a project that has no script", async () => {
    scripts = [];
    const user = await openStoryboardTab();
    expect(await screen.findByText("No storyboard yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate storyboard" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Create storyboard manually" }));
    const create = screen.getByRole("button", { name: "Create storyboard" });
    expect(create).toBeDisabled();
    await user.type(screen.getByLabelText("Storyboard title"), "  Danube corridor ");
    await user.type(screen.getByLabelText("Storyboard description (optional)"), "River history");
    await user.click(create);
    expect(invoke).toHaveBeenCalledWith("create_manual_storyboard", { projectId: 4, scriptId: null, title: "Danube corridor", description: "River history" });
    expect(await screen.findByText("Storyboard created. Add its first scene below.")).toBeInTheDocument();
    expect(await screen.findByText("No scenes yet")).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Danube corridor · 0 scenes" })).toBeInTheDocument();

    await user.type(screen.getByLabelText("New scene title"), "Vienna");
    await user.type(screen.getByLabelText("New scene narration (optional)"), "The river bends.");
    await user.click(screen.getByRole("button", { name: "Add scene" }));
    expect(invoke).toHaveBeenCalledWith("create_storyboard_scene", { projectId: 4, storyboardId: 70, title: "Vienna", narrationText: "The river bends.", description: "" });
    expect(await screen.findByLabelText("Scene title")).toHaveValue("Vienna");
    expect(screen.getByLabelText("New scene title")).toHaveValue("");
    expect(screen.queryByText("No scenes yet")).not.toBeInTheDocument();
    expect(invoke.mock.calls.some(([command]) => /^generate_/.test(command))).toBe(false);
  });

  it("keeps storyboard and scene edits when another storyboard is opened and reopened", async () => {
    boards = [boardRow(71, "Rhine", [sceneRow(61, "Cologne")]), boardRow(70, null)];
    const user = await openStoryboardTab();
    const picker = await screen.findByLabelText("Saved boards");
    await waitFor(() => expect(picker).toHaveValue("71"));
    expect(screen.getByRole("option", { name: "Storyboard #70 · 0 scenes" })).toBeInTheDocument();
    const details = within(screen.getByRole("form", { name: "Storyboard details" }));
    await user.clear(details.getByLabelText("Storyboard title"));
    await user.type(details.getByLabelText("Storyboard title"), "Upper Rhine");
    await user.click(details.getByRole("button", { name: "Save storyboard details" }));
    expect(await screen.findByText("Storyboard details saved.")).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Scene title"));
    await user.type(screen.getByLabelText("Scene title"), "Basel");
    await user.click(screen.getByRole("button", { name: "Save scene" }));
    expect(await screen.findByText("Scene saved.")).toBeInTheDocument();
    expect(invoke).toHaveBeenCalledWith("update_storyboard_scene", expect.objectContaining({ projectId: 4, sceneId: 61 }));

    await user.selectOptions(picker, "70");
    expect(screen.getByText("No scenes yet")).toBeInTheDocument();
    await user.selectOptions(picker, "71");
    expect(screen.getByLabelText("Storyboard title")).toHaveValue("Upper Rhine");
    expect(screen.getByLabelText("Scene title")).toHaveValue("Basel");
  });

  it("keeps what was typed when saving fails", async () => {
    boards = [boardRow(70, "Danube")];
    overrides.create_storyboard_scene = () => { throw "Backend request failed; check its connection"; };
    const user = await openStoryboardTab();
    await user.type(await screen.findByLabelText("New scene title"), "Vienna");
    await user.click(screen.getByRole("button", { name: "Add scene" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Backend request failed");
    expect(screen.getByLabelText("New scene title")).toHaveValue("Vienna");
    expect(screen.getByText("No scenes yet")).toBeInTheDocument();
  });

  it("shows loading, then offers a retry when storyboards cannot be loaded", async () => {
    let rejectLoad: (reason: string) => void = () => {};
    overrides.script_storyboards = () => new Promise((_, reject) => { rejectLoad = reject; });
    const user = await openStoryboardTab();
    expect(await screen.findByText("Loading storyboards…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "New storyboard" })).toBeDisabled();
    rejectLoad("Backend is disconnected");
    expect(await screen.findByText("Storyboards could not be loaded")).toBeInTheDocument();
    expect(screen.queryByText("No storyboard yet")).not.toBeInTheDocument();
    delete overrides.script_storyboards;
    boards = [boardRow(70, "Danube")];
    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByLabelText("Storyboard title")).toHaveValue("Danube");
  });
});
