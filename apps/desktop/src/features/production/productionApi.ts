import { invoke } from "@tauri-apps/api/core";
import type { Cue, EngineStatus, FontFamily, ImportResult, MediaAsset, ProductionSources, RenderJob, Timeline, TimelineContent, TimelineSummary } from "../../types/production";

export const productionApi = {
  engine: (projectId: number) => invoke<EngineStatus>("production_engine_status", { projectId }),
  fonts: (projectId: number) => invoke<FontFamily[]>("production_fonts", { projectId }),
  sources: (projectId: number) => invoke<ProductionSources>("production_sources", { projectId }),
  assets: (projectId: number) => invoke<MediaAsset[]>("list_media_assets", { projectId }),
  importAssets: (projectId: number) => invoke<ImportResult>("import_media_assets", { projectId }),
  deleteAsset: (projectId: number, assetId: number, force: boolean) => invoke<void>("delete_media_asset", { projectId, assetId, force }),
  cues: (projectId: number, assetId: number) => invoke<{ cues: Cue[]; adjusted: number }>("media_asset_cues", { projectId, assetId }),
  timelines: (projectId: number) => invoke<TimelineSummary[]>("list_production_timelines", { projectId }),
  createTimeline: (projectId: number, name: string) => invoke<Timeline>("create_production_timeline", { projectId, name }),
  timeline: (projectId: number, timelineId: number) => invoke<Timeline>("get_production_timeline", { projectId, timelineId }),
  saveTimeline: (projectId: number, timelineId: number, revision: number, content: TimelineContent) => invoke<Timeline>("save_production_timeline", { projectId, timelineId, payload: { revision, ...content } }),
  deleteTimeline: (projectId: number, timelineId: number) => invoke<void>("delete_production_timeline", { projectId, timelineId }),
  render: (projectId: number, timelineId: number, preview?: { startMs: number; endMs: number }) => invoke<RenderJob>("start_production_render", { projectId, timelineId, preview: Boolean(preview), startMs: preview?.startMs ?? null, endMs: preview?.endMs ?? null }),
  renders: (projectId: number) => invoke<RenderJob[]>("list_production_renders", { projectId }),
  renderJob: (projectId: number, jobId: number) => invoke<RenderJob>("get_production_render", { projectId, jobId }),
  cancelRender: (projectId: number, jobId: number) => invoke<RenderJob>("cancel_production_render", { projectId, jobId }),
  deleteRender: (projectId: number, jobId: number) => invoke<void>("delete_production_render", { projectId, jobId }),
  revealRender: (projectId: number, jobId: number) => invoke<void>("reveal_production_render", { projectId, jobId }),
  exportRender: (projectId: number, jobId: number, suggestedName: string) => invoke<boolean>("export_production_render", { projectId, jobId, suggestedName }),
};

/** Files are served by the desktop shell, which checks the project and hides the real location. */
export function mediaUrl(projectId: number, kind: "asset" | "thumbnail" | "geo" | "storyboard" | "render" | "generated" | "generated-thumbnail", id: number, version: string | number = 0): string {
  return `http://gcmedia.localhost/${projectId}/${kind}/${id}?v=${encodeURIComponent(version)}`;
}

export function errorText(reason: unknown): string { return typeof reason === "string" ? reason : "The request failed. Please try again."; }

export function formatTime(ms: number, tenths = false): string {
  const total = Math.max(0, Math.round(ms / 100)) / 10, hours = Math.floor(total / 3600), minutes = Math.floor(total / 60) % 60, seconds = total % 60;
  const tail = tenths ? seconds.toFixed(1).padStart(4, "0") : String(Math.floor(seconds)).padStart(2, "0");
  return `${hours ? `${hours}:${String(minutes).padStart(2, "0")}` : minutes}:${tail}`;
}

export function formatSize(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : bytes < 1024 ** 3 ? `${(bytes / 1024 ** 2).toFixed(1)} MB` : `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}
