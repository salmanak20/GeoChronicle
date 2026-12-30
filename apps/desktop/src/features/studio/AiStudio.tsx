import { useCallback, useEffect, useMemo, useState } from "react";
import type { MediaAsset, ProductionSources } from "../../types/production";
import type { Project } from "../../types/project";
import type { AiOverview, GeneratedFile, GenerationJob, GenerationKind, GenerationRequest } from "../../types/studio";
import { errorText, formatSize, formatTime, mediaUrl, productionApi } from "../production/productionApi";
import { ProjectPicker } from "../production/ProjectPicker";
import { placeNarration } from "../production/timelineModel";
import { projectApi } from "../projects/projectApi";
import { GenerationForm } from "./GenerationForm";
import { isWorking, studioApi } from "./studioApi";
import "../production/production.css";
import "./studio.css";

const KINDS: { id: GenerationKind; name: string; hint: string }[] = [{ id: "image", name: "Pictures", hint: "Illustrations and backgrounds" }, { id: "video", name: "Video", hint: "Short clips from text or a picture" }, { id: "speech", name: "Narration", hint: "Spoken text for the narration track" }];
const STATUS = { queued: "Waiting", running: "Working", completed: "Finished", failed: "Failed", cancelled: "Cancelled" };
const POLL_MS = 2000;

type Props = { projectId?: number; onSelectProject: (project: Project) => void; onOpenSettings: () => void; onBack: () => void };
export function AiStudio({ projectId, onSelectProject, onBack, onOpenSettings }: Props) {
  if (!projectId) return <ProjectPicker eyebrow="AI STUDIO" action="Open AI Studio" onSelect={onSelectProject} onBack={onBack} />;
  return <Studio projectId={projectId} onBack={onBack} onOpenSettings={onOpenSettings} />;
}

function Studio({ projectId, onBack, onOpenSettings }: { projectId: number; onBack: () => void; onOpenSettings: () => void }) {
  const [overview, setOverview] = useState<AiOverview | null>(null), [project, setProject] = useState<Project | null>(null), [assets, setAssets] = useState<MediaAsset[]>([]), [sources, setSources] = useState<ProductionSources | null>(null), [jobs, setJobs] = useState<GenerationJob[]>([]);
  const [kind, setKind] = useState<GenerationKind>("image"), [preset, setPreset] = useState<{ request: GenerationRequest; id: number } | null>(null), [selected, setSelected] = useState<Set<number>>(new Set()), [open, setOpen] = useState<GeneratedFile | null>(null);
  const [failure, setFailure] = useState(""), [notice, setNotice] = useState<{ text: string; error?: boolean } | null>(null);

  const load = useCallback(async () => {
    setFailure("");
    try {
      const [providers, details, media, material, rows] = await Promise.all([studioApi.providers(), projectApi.get(projectId), productionApi.assets(projectId), productionApi.sources(projectId), studioApi.jobs(projectId)]);
      setOverview(providers); setProject(details); setAssets(media); setSources(material); setJobs(rows);
    } catch (reason) { setFailure(errorText(reason)); }
  }, [projectId]);
  useEffect(() => { void load(); }, [load]);

  const working = jobs.some(isWorking);
  useEffect(() => {
    if (!working) return;
    const timer = window.setInterval(() => { studioApi.jobs(projectId).then(setJobs).catch(() => { /* The next poll tries again. */ }); }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [working, projectId]);

  const replace = (job: GenerationJob) => setJobs(rows => rows.some(row => row.id === job.id) ? rows.map(row => row.id === job.id ? job : row) : [job, ...rows]);
  const attempt = async (task: () => Promise<string | void>) => { setNotice(null); try { const text = await task(); if (text) setNotice({ text }); } catch (reason) { setNotice({ text: errorText(reason), error: true }); } };
  const importFiles = async (ids: number[]) => {
    const added: MediaAsset[] = [];
    try {
      for (const id of ids) {
        const asset = await studioApi.importFile(projectId, id);
        added.push(asset);
        setJobs(rows => rows.map(job => ({ ...job, files: job.files.map(file => file.id === id ? { ...file, asset_id: asset.id } : file) })));
        setSelected(current => { const next = new Set(current); next.delete(id); return next; });
      }
    } finally { if (added.length) setAssets(rows => [...added, ...rows.filter(row => !added.some(item => item.id === row.id))]); }
    return added;
  };
  const addToTimeline = (job: GenerationJob, file: GeneratedFile) => attempt(async () => {
    const [asset] = await importFiles([file.id]), [latest] = await productionApi.timelines(projectId);
    const row = latest ? await productionApi.timeline(projectId, latest.id) : await productionApi.createTimeline(projectId, "Main timeline");
    const { name, subtitle_style, export_settings, tracks, chapters } = row;
    await productionApi.saveTimeline(projectId, row.id, row.revision, placeNarration({ name, subtitle_style, export_settings, tracks, chapters }, asset, job.request.narration_segment_id ?? null, `Narration · ${job.request.voice_name ?? job.model_name}`));
    return `Added to the narration track of “${row.name}”.`;
  });
  const shown = useMemo(() => jobs.filter(job => job.kind === kind), [jobs, kind]);
  const pending = shown.flatMap(job => job.files).filter(file => selected.has(file.id) && file.asset_id === null);
  const nameOf = (job: GenerationJob) => job.request.prompt.replace(/\s+/g, " ").trim().slice(0, 60);

  if (failure) return <section className="content"><div className="inline-error" role="alert"><span>{failure}</span><button className="secondary-button" onClick={() => void load()}>Retry</button></div></section>;
  if (!overview || !project) return <section className="content"><p role="status" className="welcome-subtitle">Loading AI Studio…</p></section>;

  return <section className="content studio-page"><div className="content-title-row"><div><div className="eyebrow"><span className="eyebrow-line" /> AI STUDIO</div><h1 dir="auto">{project.name}<span className="heading-period">.</span></h1><p className="welcome-subtitle">Generate material with your Google Gemini account, or another provider you added, then import what you want to use.</p></div><button className="secondary-button" onClick={onBack}>← Project</button></div>
    <nav className="studio-kinds" aria-label="What to generate">{KINDS.map(item => <button key={item.id} className={kind === item.id ? "selected" : ""} aria-pressed={kind === item.id} onClick={() => { setKind(item.id); setPreset(null); }}><strong>{item.name}</strong><small>{item.hint}</small></button>)}</nav>
    {notice && <div className={notice.error ? "inline-error" : "content-success"} role={notice.error ? "alert" : "status"}><span>{notice.text}</span><button className="secondary-button" onClick={() => setNotice(null)}>Dismiss</button></div>}
    <div className="studio-grid">
      <div className="studio-panel"><GenerationForm key={`${kind}-${preset?.id ?? 0}`} kind={kind} overview={overview} images={assets.filter(asset => asset.kind === "image" && asset.available)} sources={sources} aspectRatio={project.aspect_ratio} language={project.language} preset={preset?.request ?? null} onOpenSettings={onOpenSettings} onGenerate={async request => { replace(await studioApi.create(projectId, request)); }} /></div>
      <div className="studio-results"><div className="section-heading"><div><h2>Results</h2><p>Results stay with this project until you delete them.</p></div>{pending.length > 0 && <button className="primary-button" onClick={() => void attempt(async () => { const added = await importFiles(pending.map(file => file.id)); return `${added.length} imported into the media library.`; })}>Import {pending.length} selected</button>}</div>
        {!shown.length && <div className="projects-empty"><h2>Nothing generated yet</h2><p>Describe what you need and choose a model. Results appear here.</p></div>}
        {shown.map(job => <article className={`job ${job.status}`} key={job.id} aria-label={`${STATUS[job.status]}: ${nameOf(job)}`}>
          <header><span className="job-status">{STATUS[job.status]}</span><small>{job.provider_name} · {job.model_name} · {new Date(job.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</small></header>
          <p className="job-prompt" dir="auto" title={job.request.prompt}>{job.request.prompt}</p>
          {isWorking(job) && <div className="job-progress" role="status">{job.progress === null ? <progress aria-label="Working" /> : <progress max={100} value={job.progress} aria-label="Progress" />}<span>{job.stage}{job.progress === null ? "" : ` · ${Math.round(job.progress)}%`}</span></div>}
          {job.error && <p className="production-note error">{job.error}</p>}
          {job.files.length > 0 && <div className={`job-files ${job.kind}`}>{job.files.map(file => <GeneratedItem key={file.id} projectId={projectId} file={file} selected={selected.has(file.id)} onOpen={() => setOpen(file)} onSelect={() => setSelected(current => { const next = new Set(current); if (!next.delete(file.id)) next.add(file.id); return next; })} onImport={() => void attempt(async () => { await importFiles([file.id]); return "Imported into the media library."; })} onExport={() => void attempt(async () => await studioApi.exportFile(projectId, file.id, nameOf(job)) ? "Copy saved." : undefined)} onNarration={job.kind === "speech" ? () => void addToTimeline(job, file) : undefined} />)}</div>}
          <footer>{isWorking(job) ? <button className="secondary-button" onClick={() => void attempt(async () => { replace(await studioApi.cancel(projectId, job.id)); })}>Cancel</button> : <>
            {(job.status === "failed" || job.status === "cancelled") && <button className="secondary-button" onClick={() => void attempt(async () => { replace(await studioApi.retry(projectId, job.id)); })}>Try again</button>}
            <button className="text-button" onClick={() => setPreset({ request: { ...job.request, kind: job.kind, provider: job.provider, model: job.model }, id: Date.now() })}>{job.kind === "speech" ? "Edit and regenerate" : "Use these settings"}</button>
            <button className="text-button" onClick={() => { if (window.confirm("Delete this result? Files that you imported stay in the media library.")) void attempt(async () => { await studioApi.remove(projectId, job.id); setJobs(rows => rows.filter(row => row.id !== job.id)); }); }}>Delete</button></>}</footer>
        </article>)}
      </div>
    </div>
    {open && <Viewer projectId={projectId} file={open} onClose={() => setOpen(null)} />}
  </section>;
}

function GeneratedItem({ projectId, file, selected, onOpen, onSelect, onImport, onExport, onNarration }: { projectId: number; file: GeneratedFile; selected: boolean; onOpen: () => void; onSelect: () => void; onImport: () => void; onExport: () => void; onNarration?: () => void }) {
  const source = mediaUrl(projectId, "generated", file.id), about = [file.width ? `${file.width}×${file.height}` : "", file.duration_ms ? formatTime(file.duration_ms, true) : "", formatSize(file.size_bytes)].filter(Boolean).join(" · ");
  if (!file.available) return <div className="generated-item"><p className="field-hint">This file is missing. Generate it again.</p></div>;
  return <div className="generated-item">
    {file.kind === "image" ? <button className="generated-picture" onClick={onOpen} aria-label="View full size"><img src={mediaUrl(projectId, "generated-thumbnail", file.id)} alt="Generated picture" loading="lazy" /></button> : file.kind === "video" ? <video controls preload="metadata" src={source} aria-label="Generated video" /> : <audio controls preload="metadata" src={source} aria-label="Generated narration" />}
    <small>{about}</small>
    <div className="asset-actions">{file.asset_id === null ? <>{file.kind === "image" && <label className="check-field"><input type="checkbox" checked={selected} onChange={onSelect} /> Select</label>}<button className="secondary-button" onClick={onImport}>Import</button></> : <span className="imported">In media library</span>}{onNarration && <button className="secondary-button" onClick={onNarration}>Add to narration track</button>}<button className="text-button" onClick={onExport}>Save a copy…</button></div>
  </div>;
}

function Viewer({ projectId, file, onClose }: { projectId: number; file: GeneratedFile; onClose: () => void }) {
  useEffect(() => { const close = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); }; window.addEventListener("keydown", close); return () => window.removeEventListener("keydown", close); }, [onClose]);
  return <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Generated picture" onClick={onClose}><div className="picture-viewer" onClick={event => event.stopPropagation()}><img src={mediaUrl(projectId, "generated", file.id)} alt="Generated picture" /><button autoFocus className="secondary-button" onClick={onClose}>Close</button></div></div>;
}
