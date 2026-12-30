export type ResearchSession = {
  id: number; project_id: number; topic: string; configuration: Record<string, unknown>;
  status: "pending" | "running" | "completed" | "failed"; progress: string | null; error: string | null;
  overview: string | null; perspectives: string[]; events?: ResearchEvent[]; basis?: "sources" | "general_knowledge"; unread_links?: { url: string; reason: string }[]; note?: string | null; created_at: string; completed_at: string | null;
};
export type ResearchEvent = { date: string; title: string; description: string; uncertain: boolean; source_urls: string[] };
export type ResearchSource = {
  id: number; title: string; url: string; publisher: string | null; author: string | null;
  publication_date: string | null; retrieved_at: string; source_type: string; content: string | null;
  summary: string | null; reliability_assessment: string | null; provenance: Record<string, unknown>;
};
export type ClaimSource = { id: number; title: string; url: string; publisher: string | null; relationship_type: string; evidence: string | null };
export type Claim = { id: number; session_id: number; text: string; category: "fact" | "interpretation" | "estimate" | "opinion"; verification_status: string; confidence: number | null; reviewer_notes: string | null; uncertainty?: string | null; sources: ClaimSource[] };
export type ScriptSection = { id: number; section_key: string; title: string; content: string; approved: boolean; position: number };
export type ScriptDocument = { id: number; project_id: number; research_session_id: number | null; title: string; updated_at: string; sections: ScriptSection[] };
export type Scene = { id: number; scene_number: number; title: string; script_section_key: string | null; narration_text: string; description: string; duration_seconds: number; visual_direction: string; historical_events: string[]; geographic_references: string[]; claim_ids: number[]; source_ids: number[]; transition_suggestion: string | null; map_plan?: MapPlan | null };
export type MapPlan = { places: { name: string; latitude: number; longitude: number; note: string }[]; route: boolean; instructions: string; camera: string | null };
export type Storyboard = { id: number; script_id: number; title: string | null; description: string | null; schema_version: string; scenes: Scene[] };
export type NarrationSegment = { id?: number; scene_id: number; scene_number?: number; segment_number: number; paragraph_number?: number; text: string; estimated_duration_seconds: number };
export type ProviderStatus = { search_provider: string; search_endpoint: string; search_available: boolean; ai_provider: string; ai_endpoint: string; ai_model: string; ai_available: boolean; credentials_store: string };
export type FactCheck = { id: number; suggested_status: string; confidence: number | null; supporting_evidence: string[]; contradicting_evidence: string[]; method: string; created_at: string; review_required: boolean };

type Basis = "fact" | "interpretation";
export type AnalysisReport = {
  title: string; summary: string; context: string; interpretations: string[]; open_questions: string[];
  developments: { title: string; period: string; description: string; basis: Basis; claim_ids: number[] }[];
  relationships: { cause: string; effect: string; explanation: string; basis: Basis; claim_ids: number[] }[];
};
export type VerificationReport = { summary: string; findings: { quote: string; verdict: "supported" | "unsupported" | "contradicted" | "possibly_inaccurate"; explanation: string; claim_ids: number[]; source_ids: number[]; section_key: string | null }[] };
export type AiTaskRequest = { task: "script"; research_session_id: number | null; audience: string; narrative_structure: string } | { task: "scenes" | "fact_check"; script_id: number } | { task: "analysis"; research_session_id: number; focus: string };
export type AiTask = {
  id: number; project_id: number; task: AiTaskRequest["task"]; status: "running" | "completed" | "failed" | "cancelled"; model: string | null; model_name: string | null; inputs: { research_session_id?: number | null; script_id?: number };
  result: AnalysisReport | VerificationReport | { script_id: number; storyboard_id?: number } | null; error_code: string | null; message: string | null; created_at: string; finished_at: string | null;
};
