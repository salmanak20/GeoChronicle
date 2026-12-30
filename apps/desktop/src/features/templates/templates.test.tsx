import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PickTemplate, SaveTemplate } from "./TemplateDialogs";
import { Templates } from "./Templates";

const { invoke } = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

const document_ = { settings: { aspect_ratio: "16:9", visual_style: "documentary", export: { resolution: "1080p", fps: 25, quality: "standard" }, subtitles: {} }, maps: [], tracks: [{ kind: "visual", name: "Footage", role: "standard", clips: [{ kind: "map", start_ms: 0, duration_ms: 8000, label: "Overview" }] }, { kind: "audio", name: "Narration", role: "narration", clips: [] }], chapters: [{ title: "Opening", start_ms: 0 }], defaults: { text_styles: {}, transition: "crossfade", transition_ms: 800, picture_ms: 6000, look: { look: "none" } } };
const row = (id: string, name: string, built_in: boolean) => ({ id, name, description: `About ${name}`, category: "History", built_in, updated_at: null, aspect_ratio: "16:9", resolution: "1080p", fps: 25, duration_ms: 60_000, tracks: ["Footage", "Narration"], chapters: ["Opening"], maps: 1 });
let rows: ReturnType<typeof row>[];
const sent = (command: string) => invoke.mock.calls.filter(call => call[0] === command).slice(-1)[0]?.[1];

beforeEach(() => {
  vi.restoreAllMocks(); invoke.mockReset(); rows = [row("country-profile", "Country Profile", true), row("12", "My format", false)];
  invoke.mockImplementation((command: string, args) => Promise.resolve(({
    list_templates: () => rows, get_template: () => ({ ...rows.find(item => item.id === args.templateId)!, document: document_ }), create_project_from_template: () => ({ project: { id: 9, name: args.payload.name }, timeline_id: 4 }), duplicate_template: () => ({ ...row("13", "Country Profile copy", false), document: document_ }),
    update_template: () => ({ ...rows[1], ...args.payload }), import_template: () => null, export_template: () => true, add_timeline_from_template: () => ({ id: 77, name: "Country Profile" }), save_timeline_as_template: () => ({ ...rows[1], name: args.payload.name }),
  } as Record<string, () => unknown>)[command]?.()));
});

describe("templates", () => {
  it("previews a template and creates a project from it", async () => {
    const created = vi.fn(), user = userEvent.setup(); render(<Templates onCreated={created} />); await user.click(await screen.findByRole("button", { name: /Country Profile/ })); expect(await screen.findByRole("img", { name: "Timeline with Footage, Narration" })).toBeInTheDocument(); expect(screen.getByText("Crossfades of 0.8 s")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull(); expect(screen.queryByRole("button", { name: "Delete" })).toBeNull(); await user.click(screen.getByRole("button", { name: "Create a project from this" })); await user.click(screen.getByRole("button", { name: "Create project" })); expect(screen.getByRole("alert")).toHaveTextContent("Enter a project name");
    await user.type(screen.getByLabelText("Project name"), "Pakistan"); await user.type(screen.getByLabelText("Topic"), "Geography"); await user.click(screen.getByRole("button", { name: "Create project" })); await waitFor(() => expect(created).toHaveBeenCalledWith({ id: 9, name: "Pakistan" })); expect(sent("create_project_from_template")).toEqual({ templateId: "country-profile", payload: { name: "Pakistan", topic: "Geography" } });
  });
  it("edits its own templates and leaves the rest of the document alone", async () => {
    const user = userEvent.setup(); render(<Templates onCreated={() => {}} />); await user.click(await screen.findByRole("button", { name: /My format/ })); await user.click(await screen.findByRole("button", { name: "Edit" })); const name = screen.getByLabelText("Name"); await user.clear(name); await user.type(name, "Weekly"); await user.selectOptions(screen.getByLabelText("Between pictures"), "none"); const track = screen.getByLabelText("Name of track 1"); await user.clear(track); await user.type(track, "Shots"); await user.click(screen.getByRole("button", { name: "Save template" }));
    await waitFor(() => expect(sent("update_template")).toEqual({ templateId: "12", payload: { name: "Weekly", description: "About My format", category: "History", document: { ...document_, tracks: [{ ...document_.tracks[0], name: "Shots" }, document_.tracks[1]], defaults: { ...document_.defaults, transition: "none", transition_ms: 0 } } } })); expect(await screen.findByText("Template saved.")).toBeInTheDocument();
  });
  it("duplicates, exports, and deletes", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true), user = userEvent.setup(); render(<Templates onCreated={() => {}} />); await user.click(await screen.findByRole("button", { name: /Country Profile/ })); await user.click(await screen.findByRole("button", { name: "Duplicate" })); expect(await screen.findByText(/Copy created/)).toBeInTheDocument(); await user.click(screen.getByRole("button", { name: "Export…" })); expect(await screen.findByText("Template exported.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete" })); await waitFor(() => expect(sent("delete_template")).toEqual({ templateId: "13" })); expect(confirm).toHaveBeenCalled(); expect(await screen.findByText("Template deleted.")).toBeInTheDocument();
  });
  it("says nothing when an import is dismissed, and explains a refused file", async () => {
    const user = userEvent.setup(); render(<Templates onCreated={() => {}} />); const button = await screen.findByRole("button", { name: "Import template…" }); await user.click(button); expect(screen.queryByRole("status")).toBeNull(); invoke.mockImplementationOnce(() => Promise.reject("This is not a GeoChronicle template.")); await user.click(button); expect(await screen.findByRole("alert")).toHaveTextContent("not a GeoChronicle template");
  });
  it("adds a timeline to an open project and saves one as a template", async () => {
    const user = userEvent.setup(), added = vi.fn(), saved = vi.fn(), { rerender } = render(<PickTemplate projectId={3} aspectRatio="9:16" onAdded={added} onClose={() => {}} />); expect((await screen.findAllByText(/made for 16:9/)).length).toBe(2); await user.click(screen.getByRole("button", { name: /Country Profile/ })); await waitFor(() => expect(added).toHaveBeenCalledWith({ id: 77, name: "Country Profile" }));
    rerender(<SaveTemplate projectId={3} timelineId={5} name="Main" onSaved={saved} onClose={() => {}} />); await user.click(screen.getByRole("button", { name: "Save template" })); await waitFor(() => expect(saved).toHaveBeenCalledWith("Main")); expect(sent("save_timeline_as_template")).toEqual({ payload: { name: "Main", description: "", category: "Custom", project_id: 3, timeline_id: 5 } });
  });
});
