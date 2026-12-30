import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import type { Timeline } from "../../types/production";
import type { TemplateSummary } from "../../types/studio";
import { errorText, formatTime } from "../production/productionApi";
import { templateApi } from "./templateApi";

function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => { const close = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); }; window.addEventListener("keydown", close); return () => window.removeEventListener("keydown", close); }, [onClose]);
  return <div className="modal-backdrop" onClick={onClose}><div className="notice-modal template-dialog" role="dialog" aria-modal="true" aria-label={title} onClick={event => event.stopPropagation()}><button className="modal-close" aria-label="Close" onClick={onClose}>×</button><h2>{title}</h2>{children}</div></div>;
}

/** Adds a timeline to the project that is open. Its other timelines are not touched. */
export function PickTemplate({ projectId, aspectRatio, onAdded, onClose }: { projectId: number; aspectRatio: string; onAdded: (timeline: Timeline) => void; onClose: () => void }) {
  const [rows, setRows] = useState<TemplateSummary[] | null>(null), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  useEffect(() => { templateApi.list().then(setRows).catch(reason => setError(errorText(reason))); }, []);
  const add = async (row: TemplateSummary) => { setBusy(true); setError(""); try { onAdded(await templateApi.addTimeline(projectId, row.id)); } catch (reason) { setError(errorText(reason)); setBusy(false); } };
  return <Dialog title="New timeline from a template" onClose={onClose}>{error && <p className="form-error" role="alert">{error}</p>}{!rows && !error && <p role="status">Loading templates…</p>}
    <ul className="template-choices">{rows?.map(row => <li key={row.id}><button disabled={busy} onClick={() => void add(row)}><strong>{row.name}</strong><small>{formatTime(row.duration_ms)} · {row.chapters.length} chapters{row.aspect_ratio === aspectRatio ? "" : ` · made for ${row.aspect_ratio}`}</small></button></li>)}</ul></Dialog>;
}

export function SaveTemplate({ projectId, timelineId, name, onSaved, onClose }: { projectId: number; timelineId: number; name: string; onSaved: (name: string) => void; onClose: () => void }) {
  const [fields, setFields] = useState({ name, description: "", category: "Custom" }), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent) => { event.preventDefault(); setBusy(true); setError(""); try { onSaved((await templateApi.fromTimeline({ ...fields, name: fields.name.trim(), project_id: projectId, timeline_id: timelineId })).name); } catch (reason) { setError(errorText(reason)); setBusy(false); } };
  return <Dialog title="Save as template" onClose={onClose}><p>Keeps the tracks, titles, maps, chapters, and settings. Media, narration, and subtitles are left out.</p>
    <form className="template-form" onSubmit={event => void submit(event)}><label className="form-field"><span>Name</span><input autoFocus required maxLength={120} value={fields.name} onChange={event => setFields({ ...fields, name: event.target.value })} /></label><label className="form-field"><span>Description</span><textarea rows={2} maxLength={600} value={fields.description} onChange={event => setFields({ ...fields, description: event.target.value })} /></label><label className="form-field"><span>Category</span><input required maxLength={60} value={fields.category} onChange={event => setFields({ ...fields, category: event.target.value })} /></label>
      {error && <p className="form-error" role="alert">{error}</p>}<button className="primary-button" disabled={busy || !fields.name.trim()}>{busy ? "Saving…" : "Save template"}</button></form></Dialog>;
}
