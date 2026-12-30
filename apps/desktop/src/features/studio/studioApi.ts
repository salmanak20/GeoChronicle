import { invoke } from "@tauri-apps/api/core";
import type { MediaAsset } from "../../types/production";
import type { AiModel, AiOverview, AiProvider, AiUsage, GenerationJob, GenerationKind, GenerationRequest, ModelChoice, Voice } from "../../types/studio";

export const studioApi = {
  providers: () => invoke<AiOverview>("ai_providers"),
  setEnabled: (provider: string, enabled: boolean) => invoke<AiOverview>("set_ai_provider_enabled", { provider, enabled }),
  check: (provider: string) => invoke<AiOverview>("check_ai_provider", { provider }),
  voices: (provider: string) => invoke<Voice[]>("ai_voices", { provider }),
  setDefault: (kind: GenerationKind, choice: ModelChoice | null) => invoke<AiOverview>("set_ai_default", { kind, choice }),
  setTextModel: (task: string, model: string | null) => invoke<AiOverview>("set_text_model", { task, model }),
  usage: () => invoke<AiUsage>("ai_usage"),
  saveKey: (name: string, key: string) => invoke<void>("save_ai_credential", { name, key }),
  deleteKey: (name: string) => invoke<void>("delete_ai_credential", { name }),
  jobs: (projectId: number) => invoke<GenerationJob[]>("list_generations", { projectId }),
  create: (projectId: number, payload: GenerationRequest) => invoke<GenerationJob>("create_generation", { projectId, payload }),
  cancel: (projectId: number, jobId: number) => invoke<GenerationJob>("cancel_generation", { projectId, jobId }),
  retry: (projectId: number, jobId: number) => invoke<GenerationJob>("retry_generation", { projectId, jobId }),
  remove: (projectId: number, jobId: number) => invoke<void>("delete_generation", { projectId, jobId }),
  importFile: (projectId: number, fileId: number) => invoke<MediaAsset>("import_generated_file", { projectId, fileId }),
  exportFile: (projectId: number, fileId: number, suggestedName: string) => invoke<boolean>("export_generated_file", { projectId, fileId, suggestedName }),
};

export type Option = { provider: AiProvider; model: AiModel; key: string };
export const choiceKey = (choice: ModelChoice) => `${choice.provider}|${choice.model}`;

/** Every model for a kind of result. The ones that can be used now come first. */
export function modelOptions(overview: AiOverview | null, kind: GenerationKind): Option[] {
  const all = overview?.providers.flatMap(provider => provider.models.filter(model => model.kind === kind).map(model => ({ provider, model, key: choiceKey({ provider: provider.id, model: model.id }) }))) ?? [];
  return [...all.filter(option => option.provider.status === "ready"), ...all.filter(option => option.provider.status !== "ready")];
}

export const STATUS_TEXT = { ready: "Ready", no_key: "No API key", disabled: "Turned off", key_rejected: "API key rejected", unavailable: "Credential store unavailable" } as const;
export const isWorking = (job: GenerationJob) => job.status === "queued" || job.status === "running";
