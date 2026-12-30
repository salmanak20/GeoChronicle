export type GenerationKind = "image" | "video" | "speech";
/** What a model accepts. The backend enforces the same limits. */
export type AiModel = {
  id: string; label: string; kind: GenerationKind; description: string; aspects: string[]; resolutions: string[]; durations: number[]; qualities: string[]; max_count: number; max_prompt: number;
  negative_prompt: boolean; image_input: boolean; image_aspects: string[]; audio_option: boolean; speed: [number, number] | null; style: boolean; voice_settings: boolean; language: boolean; paid_only?: boolean;
};
export type ProviderStatus = "ready" | "no_key" | "disabled" | "key_rejected" | "unavailable";
export type AiProvider = { id: string; name: string; key_url: string; docs_url: string; models: AiModel[]; credential: string; enabled: boolean; has_key: boolean; status: ProviderStatus; problem: string | null; key_source?: string | null; last_check: { ok: boolean; message: string | null; checked_at: string; models?: string[] | null } | null };
export type TextModel = { id: string; label: string; description: string; paid_only: boolean };
export type TextSettings = { default: string; models: TextModel[]; tasks: { id: string; label: string; model: string }[] };
export type AiUsage = { since: string; models: { model: string; label: string; requests: number; input_tokens: number; output_tokens: number }[] };
export type ModelChoice = { provider: string; model: string };
export type AiOverview = { providers: AiProvider[]; defaults: Record<GenerationKind, ModelChoice | null>; credential_store: string; credential_store_problem: string | null; research_key: boolean; text?: TextSettings };
export type Voice = { id: string; name: string; description: string; language: string | null };
export type VoiceSettings = { stability: number | null; similarity_boost: number | null; style: number | null };
export type GenerationInput = {
  prompt: string; negative_prompt?: string | null; aspect?: string | null; resolution?: string | null; quality?: string | null; count?: number; duration?: number | null; audio?: boolean;
  voice?: string | null; voice_name?: string | null; language?: string | null; speed?: number; style?: string | null; voice_settings?: VoiceSettings | null; image_asset_id?: number | null; narration_segment_id?: number | null;
};
export type GenerationRequest = GenerationInput & ModelChoice & { kind: GenerationKind };
export type GeneratedFile = { id: number; kind: "image" | "video" | "audio"; asset_id: number | null; size_bytes: number; duration_ms: number | null; width: number | null; height: number | null; has_audio: boolean; available: boolean };
export type GenerationJob = { id: number; project_id: number; kind: GenerationKind; provider: string; provider_name: string; model: string; model_name: string; status: "queued" | "running" | "completed" | "failed" | "cancelled"; stage: string; progress: number | null; request: GenerationInput; error_code: string | null; error: string | null; created_at: string; finished_at: string | null; files: GeneratedFile[] };

export type TemplateSummary = { id: string; name: string; description: string; category: string; built_in: boolean; updated_at: string | null; aspect_ratio: string; resolution: string; fps: number; duration_ms: number; tracks: string[]; chapters: string[]; maps: number };

export type Backup = { name: string; reason: string; size_bytes: number };
export type DatabaseStatus = { revision: string | null; size_bytes: number; problems: string[] };
export type BackendStatus = { state: "starting" | "ready" | "stopping" | "stopped" | "error"; database_ready: boolean; error: string | null };
