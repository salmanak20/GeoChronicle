import { invoke } from "@tauri-apps/api/core";
import type { Timeline } from "../../types/production";
import type { Project } from "../../types/project";
import type { TemplateSummary } from "../../types/studio";

/** The parts of a template that the app reads. Everything else is kept as it came. */
export type TemplateDocument = {
  settings: { aspect_ratio: string; visual_style: string; export: { resolution: string; fps: number; quality: string }; subtitles: object };
  maps: object[]; tracks: { kind: string; name: string; role: string; clips: { kind: string; start_ms: number; duration_ms: number; label: string }[] }[]; chapters: { title: string; start_ms: number }[];
  defaults: { text_styles: Record<string, { font: string; color: string; background_color: string; bold: boolean }>; transition: string; transition_ms: number; picture_ms: number; look: { look: string } };
};
export type TemplateDetail = TemplateSummary & { document: TemplateDocument };
export type TemplateFields = { name: string; description: string; category: string };

export const templateApi = {
  list: () => invoke<TemplateSummary[]>("list_templates"),
  get: (templateId: string) => invoke<TemplateDetail>("get_template", { templateId }),
  update: (templateId: string, payload: TemplateFields & { document: TemplateDocument }) => invoke<TemplateDetail>("update_template", { templateId, payload }),
  duplicate: (templateId: string) => invoke<TemplateDetail>("duplicate_template", { templateId }),
  remove: (templateId: string) => invoke<void>("delete_template", { templateId }),
  createProject: (templateId: string, payload: { name: string; topic: string | null }) => invoke<{ project: Project; timeline_id: number }>("create_project_from_template", { templateId, payload }),
  addTimeline: (projectId: number, templateId: string) => invoke<Timeline>("add_timeline_from_template", { projectId, templateId }),
  fromTimeline: (payload: TemplateFields & { project_id: number; timeline_id: number }) => invoke<TemplateDetail>("save_timeline_as_template", { payload }),
  importFile: () => invoke<TemplateDetail | null>("import_template"),
  exportFile: (templateId: string) => invoke<boolean>("export_template", { templateId }),
};
