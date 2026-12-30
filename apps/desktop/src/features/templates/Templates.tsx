import { useCallback, useEffect, useState, type FormEvent } from "react";
import type { Project } from "../../types/project";
import type { TemplateSummary } from "../../types/studio";
import { errorText, formatTime } from "../production/productionApi";
import { templateApi, type TemplateDetail } from "./templateApi";
import "../production/production.css";
import "./templates.css";

const LANES = ["#c4a568", "#7f9ea6", "#a7b98f", "#b98f8f"];
const TRANSITIONS: Record<string, string> = { none: "Cuts", crossfade: "Crossfades", dissolve: "Dissolves" };

export function Templates({ onCreated }: { onCreated: (project: Project) => void }) {
  const [rows, setRows] = useState<TemplateSummary[] | null>(null), [open, setOpen] = useState<TemplateDetail | null>(null), [mode, setMode] = useState<"view" | "create" | "edit">("view");
  const [failure, setFailure] = useState(""), [notice, setNotice] = useState<{ text: string; error?: boolean } | null>(null), [busy, setBusy] = useState(false);
  const load = useCallback(async () => { setFailure(""); try { setRows(await templateApi.list()); } catch (reason) { setFailure(errorText(reason)); } }, []);
  useEffect(() => { void load(); }, [load]);
  const attempt = async (task: () => Promise<string | void>) => { setBusy(true); setNotice(null); try { const text = await task(); if (text) setNotice({ text }); } catch (reason) { setNotice({ text: errorText(reason), error: true }); } finally { setBusy(false); } };
  const show = (id: string, next: typeof mode = "view") => attempt(async () => { setOpen(await templateApi.get(id)); setMode(next); });
  const groups = [["Included templates", rows?.filter(row => row.built_in) ?? []], ["Your templates", rows?.filter(row => !row.built_in) ?? []]] as const;

  return <section className="content templates-page"><div className="content-title-row"><div><div className="eyebrow"><span className="eyebrow-line" /> TEMPLATES</div><h1>{open ? open.name : "Timeline templates"}<span className="heading-period">.</span></h1><p className="welcome-subtitle">{open ? open.description : "Complete starting points: tracks, titles, map movements, chapters, and sound settings, ready for your material."}</p></div>
    {open ? <button className="secondary-button" onClick={() => { setOpen(null); setMode("view"); }}>← All templates</button> : <button className="secondary-button" disabled={busy} onClick={() => void attempt(async () => { const row = await templateApi.importFile(); if (row) { await load(); return `“${row.name}” imported.`; } })}>Import template…</button>}</div>
    {notice && <div className={notice.error ? "inline-error" : "content-success"} role={notice.error ? "alert" : "status"}><span>{notice.text}</span><button className="secondary-button" onClick={() => setNotice(null)}>Dismiss</button></div>}
    {failure && <div className="inline-error" role="alert"><span>{failure}</span><button className="secondary-button" onClick={() => void load()}>Retry</button></div>}
    {!open && !rows && !failure && <p role="status" className="welcome-subtitle">Loading templates…</p>}

    {!open && rows && groups.map(([title, items]) => <section key={title} className="template-group"><h2>{title}</h2>{items.length ? <div className="template-grid">{items.map(row => <button key={row.id} className="template-card" onClick={() => void show(row.id)}><span className="template-category">{row.category}</span><strong>{row.name}</strong><p>{row.description || "No description"}</p><small>{row.aspect_ratio} · {row.fps} fps · {formatTime(row.duration_ms)} · {row.chapters.length} chapters · {row.maps} {row.maps === 1 ? "map" : "maps"}</small></button>)}</div> : <p className="field-hint">None yet. Duplicate an included template, or open a timeline and choose “Save as template”.</p>}</section>)}

    {open && mode === "view" && <>
      <div className="template-actions"><button className="primary-button" onClick={() => setMode("create")}>Create a project from this</button><button className="secondary-button" disabled={busy} onClick={() => void attempt(async () => { const row = await templateApi.duplicate(open.id); setOpen(row); await load(); return "Copy created. You can edit it."; })}>Duplicate</button>
        {!open.built_in && <button className="secondary-button" onClick={() => setMode("edit")}>Edit</button>}<button className="secondary-button" disabled={busy} onClick={() => void attempt(async () => await templateApi.exportFile(open.id) ? "Template exported." : undefined)}>Export…</button>
        {!open.built_in && <button className="danger-button subtle-danger" disabled={busy} onClick={() => { if (window.confirm(`Delete the template “${open.name}”? Projects made from it are kept.`)) void attempt(async () => { await templateApi.remove(open.id); setOpen(null); await load(); return "Template deleted."; }); }}>Delete</button>}</div>
      <TemplateOutline template={open} /></>}
    {open && mode === "create" && <CreateProject template={open} onCancel={() => setMode("view")} onCreated={onCreated} />}
    {open && mode === "edit" && <EditTemplate template={open} onCancel={() => setMode("view")} onSaved={row => { setOpen(row); setMode("view"); setNotice({ text: "Template saved." }); void load(); }} />}
  </section>;
}

/** What the timeline will look like: where clips and chapters are, and how titles are drawn. */
function TemplateOutline({ template }: { template: TemplateDetail }) {
  const { document } = template, length = Math.max(1, template.duration_ms), styles = document.defaults.text_styles, title = styles.title, label = styles.lower_third;
  const facts = [["Format", `${template.aspect_ratio} · ${template.resolution} · ${template.fps} fps`], ["Between pictures", `${TRANSITIONS[document.defaults.transition] ?? ""}${document.defaults.transition_ms ? ` of ${document.defaults.transition_ms / 1000} s` : ""}`], ["Pictures stay for", `${document.defaults.picture_ms / 1000} s`], ["Look", document.defaults.look.look === "none" ? "Natural colors" : document.defaults.look.look]];
  return <div className="template-outline">
    <div className="outline-timeline" role="img" aria-label={`Timeline with ${template.tracks.join(", ")}`}><div className="outline-chapters">{document.chapters.map(chapter => <span key={chapter.start_ms} style={{ left: `${chapter.start_ms / length * 100}%` }}>{chapter.title}</span>)}</div>
      {[...document.tracks].reverse().map((track, index) => <div className="outline-track" key={index}><small>{track.name}</small><div>{track.clips.map(clip => <i key={clip.start_ms} title={clip.label} style={{ left: `${clip.start_ms / length * 100}%`, width: `${clip.duration_ms / length * 100}%`, background: LANES[clip.kind === "map" ? 1 : 0] }} />)}{!track.clips.length && <em>{track.role === "narration" ? "Your narration" : track.role === "music" ? "Your music" : "Empty"}</em>}</div></div>)}</div>
    <div className="outline-side">{title && <div className="outline-title" style={{ color: title.color, fontFamily: `"${title.font}", serif`, fontWeight: title.bold ? 700 : 400 }}>{template.name}{label && <span style={{ background: label.background_color, color: label.color, fontFamily: `"${label.font}", sans-serif` }}>Name</span>}</div>}<dl>{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl></div>
    <p className="field-hint">Templates contain no pictures, video, or sound. Section titles, dates, and places are examples for you to replace.</p>
  </div>;
}

function CreateProject({ template, onCancel, onCreated }: { template: TemplateDetail; onCancel: () => void; onCreated: (project: Project) => void }) {
  const [name, setName] = useState(""), [topic, setTopic] = useState(""), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) { setError("Enter a project name to continue."); return; }
    setBusy(true); setError("");
    try { onCreated((await templateApi.createProject(template.id, { name: name.trim(), topic: topic.trim() || null })).project); } catch (reason) { setError(errorText(reason)); setBusy(false); }
  };
  return <div className="project-panel"><form className="project-form" onSubmit={event => void submit(event)} noValidate><div className="form-intro"><h2>New project from “{template.name}”</h2><p>The name and topic also appear in the opening title. You can change everything later.</p></div>
    <label className="form-field form-field-wide">Project name<input autoFocus maxLength={200} value={name} onChange={event => setName(event.target.value)} aria-required="true" /></label><label className="form-field form-field-wide">Topic<input maxLength={500} value={topic} onChange={event => setTopic(event.target.value)} /></label>
    {error && <p className="form-error" role="alert">{error}</p>}<div className="form-actions"><button type="button" className="secondary-button" disabled={busy} onClick={onCancel}>Cancel</button><button className="primary-button" disabled={busy}>{busy ? "Creating…" : "Create project"}</button></div></form></div>;
}

function EditTemplate({ template, onCancel, onSaved }: { template: TemplateDetail; onCancel: () => void; onSaved: (template: TemplateDetail) => void }) {
  const [fields, setFields] = useState({ name: template.name, description: template.description, category: template.category }), [document, setDocument] = useState(template.document), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const { settings, defaults } = document;
  const setSettings = (change: Partial<typeof settings>) => setDocument({ ...document, settings: { ...settings, ...change } }), setDefaults = (change: Partial<typeof defaults>) => setDocument({ ...document, defaults: { ...defaults, ...change } });
  const submit = async (event: FormEvent) => { event.preventDefault(); setBusy(true); setError(""); try { onSaved(await templateApi.update(template.id, { ...fields, document })); } catch (reason) { setError(errorText(reason)); setBusy(false); } };
  return <div className="project-panel"><form className="project-form" onSubmit={event => void submit(event)}>
    <label className="form-field form-field-wide">Name<input required maxLength={120} value={fields.name} onChange={event => setFields({ ...fields, name: event.target.value })} /></label><label className="form-field form-field-wide">Description<textarea rows={3} maxLength={600} value={fields.description} onChange={event => setFields({ ...fields, description: event.target.value })} /></label>
    <div className="form-field-grid"><label className="form-field">Category<input required maxLength={60} value={fields.category} onChange={event => setFields({ ...fields, category: event.target.value })} /></label>
      <label className="form-field">Aspect ratio<select value={settings.aspect_ratio} onChange={event => setSettings({ aspect_ratio: event.target.value })}>{["16:9", "9:16", "1:1", "4:3"].map(item => <option key={item}>{item}</option>)}</select></label>
      <label className="form-field">Resolution<select value={settings.export.resolution} onChange={event => setSettings({ export: { ...settings.export, resolution: event.target.value } })}><option>720p</option><option>1080p</option></select></label>
      <label className="form-field">Frames per second<select value={settings.export.fps} onChange={event => setSettings({ export: { ...settings.export, fps: Number(event.target.value) } })}><option>24</option><option>25</option><option>30</option></select></label>
      <label className="form-field">Between pictures<select value={defaults.transition} onChange={event => setDefaults({ transition: event.target.value, transition_ms: event.target.value === "none" ? 0 : defaults.transition_ms || 700 })}>{Object.entries(TRANSITIONS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <label className="form-field">Pictures stay for (seconds)<input type="number" min={1} max={60} step={0.5} value={defaults.picture_ms / 1000} onChange={event => setDefaults({ picture_ms: Math.round(Number(event.target.value) * 1000) })} /></label></div>
    <fieldset className="template-names"><legend>Tracks</legend>{document.tracks.map((track, index) => <input key={index} required aria-label={`Name of track ${index + 1}`} maxLength={120} value={track.name} onChange={event => setDocument({ ...document, tracks: document.tracks.map((row, at) => at === index ? { ...row, name: event.target.value } : row) })} />)}</fieldset>
    {document.chapters.length > 0 && <fieldset className="template-names"><legend>Chapters</legend>{document.chapters.map((chapter, index) => <input key={index} required aria-label={`Title of chapter ${index + 1}`} maxLength={200} value={chapter.title} onChange={event => setDocument({ ...document, chapters: document.chapters.map((row, at) => at === index ? { ...row, title: event.target.value } : row) })} />)}</fieldset>}
    <p className="field-hint">To change clips and titles, create a project from the template, edit its timeline, and save that as a template.</p>
    {error && <p className="form-error" role="alert">{error}</p>}<div className="form-actions"><button type="button" className="secondary-button" disabled={busy} onClick={onCancel}>Cancel</button><button className="primary-button" disabled={busy}>{busy ? "Saving…" : "Save template"}</button></div></form></div>;
}
