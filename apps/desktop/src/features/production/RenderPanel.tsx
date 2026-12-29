import { useState } from "react";
import type { EngineStatus, ExportSettings, Issue, RenderJob } from "../../types/production";
import { errorText, formatSize, formatTime, productionApi } from "./productionApi";

export const isActive = (job: RenderJob | null | undefined) => job?.status === "queued" || job?.status === "running";
const STATUS: Record<RenderJob["status"], string> = { queued: "Waiting", running: "Rendering", completed: "Finished", failed: "Failed", cancelled: "Cancelled" };

export function RenderPanel({ projectId, engine, settings, issues, renders, active, hasTimeline, onSettings, onRender, onCancelled, onSelectClip, onView, onDeleted, onRetryEngine }: {
  projectId: number; engine: EngineStatus | null; settings: ExportSettings; issues: Issue[]; renders: RenderJob[]; active: RenderJob | null; hasTimeline: boolean;
  onSettings: (settings: ExportSettings) => void; onRender: () => Promise<void>; onCancelled: (job: RenderJob) => void; onSelectClip: (uid: string) => void; onView: (job: RenderJob) => void; onDeleted: (job: RenderJob) => void; onRetryEngine: () => void;
}) {
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [message, setMessage] = useState("");
  const errors = issues.filter(issue => issue.severity === "error"), rendering = isActive(active);
  const run = async (task: () => Promise<void>) => { setBusy(true); setError(""); setMessage(""); try { await task(); } catch (reason) { setError(errorText(reason)); } finally { setBusy(false); } };
  const change = <K extends keyof ExportSettings>(key: K, value: ExportSettings[K]) => onSettings({ ...settings, [key]: value });
  const remove = (job: RenderJob) => { if (job.status !== "completed" || window.confirm("Delete this rendered video? Copies you saved elsewhere are kept.")) void run(async () => { await productionApi.deleteRender(projectId, job.id); onDeleted(job); }); };

  return <div className="render-panel">
    {engine && !engine.available && <div className="production-note error" role="alert"><span>{engine.message}</span> <button className="secondary-button" onClick={onRetryEngine}>Check again</button></div>}
    <div className="field-grid">
      <label className="form-field"><span>Resolution</span><select value={settings.resolution} onChange={event => change("resolution", event.target.value as ExportSettings["resolution"])}><option value="1080p">1080p</option><option value="720p">720p</option></select></label>
      <label className="form-field"><span>Frame rate</span><select value={settings.fps} onChange={event => change("fps", Number(event.target.value) as ExportSettings["fps"])}><option value={24}>24 fps</option><option value={25}>25 fps</option><option value={30}>30 fps</option></select></label>
      <label className="form-field"><span>Quality</span><select value={settings.quality} onChange={event => change("quality", event.target.value as ExportSettings["quality"])}><option value="draft">Draft (fastest)</option><option value="standard">Standard</option><option value="high">High (slower)</option></select></label>
      <p className="field-hint">MP4 with H.264 video and AAC audio{engine?.version ? ` · FFmpeg ${engine.version.split("-")[0]}` : ""}</p>
    </div>
    {issues.length > 0 && <ul className="issue-list" aria-label="Timeline checks">{issues.map((issue, index) => <li key={index} className={issue.severity}>{issue.clip_uid ? <button onClick={() => onSelectClip(issue.clip_uid!)}>{issue.message}</button> : issue.message}</li>)}</ul>}
    <button className="primary-button wide" disabled={busy || rendering || errors.length > 0 || !hasTimeline || engine?.available !== true} onClick={() => void run(onRender)}>{rendering ? "Rendering…" : "Render video"}</button>
    {active && rendering && <div className="render-progress" role="status"><div><strong>{active.kind === "preview" ? "Exact preview" : "Video"} · {active.stage}</strong><span>{Math.round(active.progress)}%</span></div><progress max={100} value={active.progress} aria-label="Render progress" /><button className="secondary-button" disabled={busy} onClick={() => void run(async () => onCancelled(await productionApi.cancelRender(projectId, active.id)))}>Cancel render</button></div>}
    {error && <p className="production-note error" role="alert">{error}</p>}{message && <p className="production-note" role="status">{message}</p>}
    <h3>Renders</h3>
    {!renders.length && <p className="field-hint">Finished videos appear here.</p>}
    <ul className="render-list">{renders.filter(job => !isActive(job)).map(job => <li key={job.id} className={job.status}>
      <div><strong>{job.kind === "preview" ? "Preview" : job.settings.timeline_name} · {STATUS[job.status]}</strong><small>{job.settings.width}×{job.settings.height} · {job.settings.fps} fps · {formatTime(job.output?.duration_ms ?? job.settings.duration_ms, true)}{job.output ? ` · ${formatSize(job.output.size_bytes)}` : ""}{job.output?.chapters ? ` · ${job.output.chapters} chapters` : ""}</small></div>
      {job.error && <p className="production-note error">{job.error}</p>}
      {job.diagnostics && <details><summary>Technical details</summary><pre>{job.diagnostics}</pre></details>}
      {job.status === "completed" && !job.available && <p className="production-note error">The video file is missing.</p>}
      <div className="asset-actions">{job.available && <><button className="secondary-button" onClick={() => onView(job)}>Play</button><button className="secondary-button" onClick={() => void run(async () => { if (await productionApi.exportRender(projectId, job.id, job.settings.timeline_name)) setMessage("Video saved."); })} disabled={busy}>Save as…</button><button className="secondary-button" onClick={() => void run(() => productionApi.revealRender(projectId, job.id))}>Show in folder</button></>}
        {job.status === "failed" && job.kind === "final" && <button className="secondary-button" disabled={busy || rendering || errors.length > 0 || engine?.available !== true} onClick={() => void run(onRender)}>Render again</button>}
        <button className="text-button" onClick={() => remove(job)} aria-label={`Delete render ${job.id}`}>Delete</button></div>
    </li>)}</ul>
  </div>;
}
