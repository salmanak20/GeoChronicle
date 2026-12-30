export type AssetKind = "image" | "video" | "audio" | "subtitle";
export type MediaAsset = { id: number; project_id: number; kind: AssetKind; name: string; size_bytes: number; duration_ms: number | null; width: number | null; height: number | null; has_audio: boolean; details: { video_codec?: string; audio_codec?: string; cues?: number }; available: boolean; has_thumbnail: boolean; created_at: string };
export type ImportResult = { imported: MediaAsset[]; failed: { name: string; message: string }[] };
export type Cue = { start_ms: number; end_ms: number; text: string };

export type TrackKind = "visual" | "audio" | "subtitle";
export type ClipKind = "asset" | "storyboard_scene" | "geo_scene" | "narration" | "subtitle" | "text";
/** Size and offset in percent of the frame, relative to where the fit setting puts the picture. */
export type Placement = { scale: number; x: number; y: number };
export type Look = "none" | "warm" | "cool" | "faded" | "sepia" | "monochrome";
export type Effects = {
  placement: Placement; move_to: Placement | null; easing: "linear" | "smooth"; opacity: number;
  brightness: number; contrast: number; saturation: number; temperature: number; look: Look; transition: "crossfade" | "dissolve";
};
export type TextPreset = "title" | "heading" | "lower_third" | "location" | "date" | "caption" | "history";
export type HistoryRange = { start: number; end: number; from_year: number; to_year: number };
export type TextStyle = {
  preset: TextPreset; font: string; size: number; detail_size: number; color: string; bold: boolean; italic: boolean; align: "left" | "center" | "right"; anchor: "top" | "middle" | "bottom";
  x: number; y: number; width: number; background: "none" | "outline" | "box"; background_color: string; background_opacity: number; history: HistoryRange | null;
};
export type Clip = {
  uid: string; kind: ClipKind; asset_id: number | null; storyboard_scene_id: number | null; geo_scene_id: number | null; narration_segment_id: number | null;
  label: string; text: string; start_ms: number; duration_ms: number; source_in_ms: number; volume: number; muted: boolean;
  fade_in_ms: number; fade_out_ms: number; crossfade_ms: number; fit: "contain" | "cover"; effects: Effects; text_style: TextStyle | null;
};
export type TrackRole = "standard" | "narration" | "music";
export type Track = { uid: string; kind: TrackKind; name: string; hidden: boolean; muted: boolean; locked: boolean; volume: number; role: TrackRole; duck: boolean; clips: Clip[] };
export type Chapter = { uid: string; title: string; start_ms: number };
export type SubtitleStyle = { font_size: number; color: string; background: "none" | "outline" | "box"; background_color: string; position: "top" | "middle" | "bottom" };
export type ExportSettings = { resolution: "720p" | "1080p"; fps: 24 | 25 | 30; quality: "draft" | "standard" | "high" };
export type TimelineContent = { name: string; subtitle_style: SubtitleStyle; export_settings: ExportSettings; tracks: Track[]; chapters: Chapter[] };
export type Issue = { severity: "error" | "warning"; code: string; message: string; clip_uid: string | null };
/** What a template sets for clips added later. */
export type TimelineDefaults = { text_styles: Partial<Record<TextPreset, TextStyle>>; transition: "none" | "crossfade" | "dissolve"; transition_ms: number; picture_ms: number; look: Effects };
export type Timeline = TimelineContent & { defaults?: TimelineDefaults | null; id: number; project_id: number; revision: number; duration_ms: number; issues: Issue[]; updated_at: string };
export type TimelineSummary = { id: number; name: string; updated_at: string };

export type SourceScene = { id: number; scene_number: number; title: string; description: string; duration_seconds: number; geo_scenes: { id: number; name: string }[]; narration: { id: number; text: string; estimated_duration_seconds: number }[] };
export type SourceStoryboard = { id: number; title: string; scenes: SourceScene[] };
export type SourceMap = { id: number; name: string; storyboard_scene_id: number | null; markers: number; routes: number; regions: number; places: string[]; camera_ms?: number };
export type ProductionSources = { storyboards: SourceStoryboard[]; geo_scenes: SourceMap[] };

export type FontFamily = { name: string; line_height: number };
export type EngineStatus = { available: boolean; version: string | null; missing: string[]; message: string | null };
export type RenderJob = {
  id: number; project_id: number; timeline_id: number | null; kind: "final" | "preview"; status: "queued" | "running" | "completed" | "failed" | "cancelled"; stage: string; progress: number;
  settings: { width: number; height: number; fps: number; quality: string; start_ms: number; duration_ms: number; timeline_name: string };
  output: { width: number; height: number; fps: number; frames: number; duration_ms: number; size_bytes: number; video_codec: string; audio_codec: string; chapters?: number } | null;
  file_name: string | null; available: boolean; error: string | null; diagnostics: string | null; created_at: string; finished_at: string | null;
};
