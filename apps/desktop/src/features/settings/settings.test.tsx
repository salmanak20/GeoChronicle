import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { BackendStatus } from "../../types/studio";
import { Settings } from "./Settings";
import { backupDate } from "./settingsApi";

const { invoke } = vi.hoisted(() => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

const BACKUP = "geochronicle-20261229-101500000000-before-update.db", READY: BackendStatus = { state: "ready", database_ready: true, error: null };
const alpha = { id: "alpha", name: "Alpha", key_url: "https://alpha.example/keys", docs_url: "", credential: "alpha", enabled: true, has_key: false, status: "no_key", problem: null, last_check: null, models: [{ id: "painter", label: "Painter", kind: "image", description: "Pictures", aspects: [], resolutions: ["1K"], durations: [], qualities: [], max_count: 1, max_prompt: 100, negative_prompt: false, image_input: false, image_aspects: [], audio_option: false, speed: null, style: false, voice_settings: false, language: false }] };
let provider: Omit<typeof alpha, "last_check"> & { last_check: unknown };
const overview = () => ({ providers: [provider], defaults: { image: null, video: null, speech: null }, credential_store: "Windows Credential Manager", credential_store_problem: null, research_key: false });
const sent = (command: string) => invoke.mock.calls.filter(call => call[0] === command).slice(-1)[0]?.[1];
const open = (backend = READY) => { const restored = vi.fn(), retry = vi.fn(); render(<Settings backend={backend} refresh={async () => {}} retry={retry} onRestored={restored} />); return { user: userEvent.setup(), restored, retry }; };

beforeEach(() => {
  vi.restoreAllMocks(); invoke.mockReset(); provider = { ...alpha };
  invoke.mockImplementation((command: string, args) => Promise.resolve(({
    app_info: () => ({ version: "1.0.0", portable: false }), ai_providers: overview, save_ai_credential: () => { provider = { ...provider, has_key: true, status: "ready" }; }, delete_ai_credential: () => { provider = { ...alpha }; },
    check_ai_provider: () => { provider = { ...provider, status: "key_rejected", last_check: { ok: false, message: "Alpha rejected the API key.", checked_at: "2026-12-30T10:00:00Z" } }; return overview(); }, set_ai_provider_enabled: () => { provider = { ...provider, enabled: args.enabled }; return overview(); }, set_ai_default: overview,
    database_status: () => ({ revision: "0012", size_bytes: 331_776, problems: [] }), list_backups: () => [{ name: BACKUP, reason: "before-update", size_bytes: 331_776 }], restore_backup: () => READY,
  } as Record<string, () => unknown>)[command]?.()));
});

describe("provider settings", () => {
  it("saves a key without keeping it on screen, checks it, and removes it", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true); const { user } = open(), field = await screen.findByLabelText("Alpha API key"); expect(field).toHaveAttribute("type", "password"); await user.type(field, "placeholder-value"); await user.click(screen.getAllByRole("button", { name: "Save key" })[0]);
    await waitFor(() => expect(sent("save_ai_credential")).toEqual({ name: "alpha", key: "placeholder-value" })); await screen.findByText("Ready"); expect(field).toHaveValue(""); expect(document.body.innerHTML).not.toContain("placeholder-value");
    await user.click(screen.getByRole("button", { name: "Test connection" })); expect(await screen.findByText(/Alpha rejected the API key/)).toBeInTheDocument(); expect(screen.getByText("API key rejected")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove key" })); await waitFor(() => expect(sent("delete_ai_credential")).toEqual({ name: "alpha" })); expect((await screen.findAllByText("No API key")).length).toBe(2);
  });
  it("turns providers off and stores preferred models", async () => {
    const { user } = open(); await user.click(await screen.findByRole("checkbox", { name: "Use this provider" })); expect(sent("set_ai_provider_enabled")).toEqual({ provider: "alpha", enabled: false }); await user.selectOptions(screen.getByLabelText("Pictures"), "alpha|painter"); expect(sent("set_ai_default")).toEqual({ kind: "image", choice: { provider: "alpha", model: "painter" } });
  });
});

describe("Gemini as the main provider", () => {
  const google = { ...alpha, id: "google", name: "Google Gemini", credential: "google", has_key: true, status: "ready", key_source: "saved" as string | null, models: [{ ...alpha.models[0], id: "banana", label: "Banana", paid_only: true }] };
  const text = { default: "helium", models: [{ id: "helium", label: "Helium", description: "Fast", paid_only: false }, { id: "carbon", label: "Carbon", description: "Best", paid_only: true }], tasks: [{ id: "research", label: "Research", model: "helium" }, { id: "script", label: "Scripts", model: "carbon" }] };
  const show = (change = {}, usage: unknown = { since: "2026-12-01", models: [{ model: "helium", label: "Helium", requests: 3, input_tokens: 1200, output_tokens: 340 }] }) => {
    const usual = invoke.getMockImplementation()!, row = () => ({ ...overview(), providers: [{ ...google, ...change }, provider], text });
    invoke.mockImplementation((command: string, args) => command === "ai_providers" || command === "set_text_model" ? Promise.resolve(row()) : command === "ai_usage" ? Promise.resolve(usage) : usual(command, args));
    return open();
  };
  it("comes first, and the others are marked optional", async () => {
    show(); expect(await screen.findByText("Main provider · Text · Pictures")).toBeInTheDocument(); expect(screen.getByText("Optional · Pictures")).toBeInTheDocument();
    const keys = screen.getAllByLabelText(/API key$/).map(field => field.getAttribute("aria-label")); expect(keys).toEqual(["Google Gemini API key", "Alpha API key", "Tavily API key"]);
  });
  it("chooses a model for each kind of text", async () => {
    const { user } = show(), field = await screen.findByLabelText("Scripts"); expect(field).toHaveValue("carbon"); expect(screen.getAllByRole("option", { name: "Carbon · needs billing" })).toHaveLength(2);
    await user.selectOptions(field, "helium"); expect(sent("set_text_model")).toEqual({ task: "script", model: "helium" });
  });
  it("shows which models a tested key cannot use, and what was used", async () => {
    show({ last_check: { ok: true, message: null, checked_at: "2026-12-30T10:00:00Z", models: ["helium"] } }); expect((await screen.findAllByRole("option", { name: "Carbon · needs billing · not offered to this key" })).length).toBe(2);
    const row = (await screen.findByRole("rowheader", { name: "Helium" })).closest("tr")!; expect(row).toHaveTextContent(`3${(1200).toLocaleString()}340`);
  });
  it("names the environment variable and does not offer to remove its key", async () => {
    show({ key_source: "GEMINI_API_KEY" }, null); expect(await screen.findByText(/environment variable GEMINI_API_KEY/)).toBeInTheDocument(); expect(screen.queryByRole("button", { name: "Remove key" })).not.toBeInTheDocument(); expect(screen.getByRole("button", { name: "Test connection" })).toBeEnabled(); expect(screen.queryByText("Gemini use this month")).not.toBeInTheDocument();
  });
});

describe("backups", () => {
  it("reads the time from the file name", () => { expect(backupDate(BACKUP)?.toISOString()).toBe("2026-12-29T10:15:00.000Z"); expect(backupDate("other.db")).toBeNull(); });
  it("restores only after confirmation", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false), { user, restored } = open(), button = await screen.findByRole("button", { name: /Restore the backup from/ }); expect(screen.getByText("The database is sound")).toBeInTheDocument();
    await user.click(button); expect(sent("restore_backup")).toBeUndefined(); confirm.mockReturnValue(true); await user.click(button); await waitFor(() => expect(restored).toHaveBeenCalledWith(READY)); expect(sent("restore_backup")).toEqual({ name: BACKUP });
  });
  it("still offers backups when the backend cannot start", async () => {
    const { user, retry } = open({ state: "error", database_ready: false, error: "The project database is damaged." }); expect(await screen.findByRole("button", { name: /Restore the backup from/ })).toBeEnabled(); expect(screen.getByText("The project database is damaged.")).toBeInTheDocument(); expect(sent("ai_providers")).toBeUndefined(); expect(invoke).not.toHaveBeenCalledWith("ai_providers"); await user.click(screen.getByRole("button", { name: "Retry backend" })); expect(retry).toHaveBeenCalled();
  });
});
