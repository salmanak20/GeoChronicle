import { useCallback, useEffect, useState } from "react";
import type { MediaAsset } from "../../types/production";
import type { Project } from "../../types/project";
import { errorText, formatSize, formatTime, mediaUrl, productionApi } from "./productionApi";
import { draggable } from "./dragItem";
import { ProjectPicker } from "./ProjectPicker";
import "./production.css";

const LABELS = { image: "Image", video: "Video", audio: "Audio", subtitle: "Subtitles" };

export function describeAsset(asset: MediaAsset): string {
  return [LABELS[asset.kind], asset.duration_ms ? formatTime(asset.duration_ms, true) : "", asset.width ? `${asset.width}×${asset.height}` : "", asset.details.cues ? `${asset.details.cues} entries` : "", formatSize(asset.size_bytes)].filter(Boolean).join(" · ");
}

/** Import, preview, place, and remove a project's media. */
export function MediaLibrary({ projectId, assets, state, onReload, onAdd, onImported, beforeRemove, onRemoved }: { projectId: number; assets: MediaAsset[]; state: "loading" | "ready" | "error"; onReload: () => void; onAdd?: (asset: MediaAsset) => void; onImported: (assets: MediaAsset[]) => void; beforeRemove?: () => Promise<boolean>; onRemoved: (asset: MediaAsset) => void | Promise<void> }) {
  const [importing, setImporting] = useState(false), [errors, setErrors] = useState<string[]>([]), [open, setOpen] = useState<number | null>(null), [unplayable, setUnplayable] = useState<number | null>(null);

  const importMedia = async () => {
    setImporting(true); setErrors([]);
    try {
      const result = await productionApi.importAssets(projectId);
      if (result.imported.length) onImported(result.imported);
      setErrors(result.failed.map(item => `${item.name}: ${item.message}`));
    } catch (reason) { setErrors([errorText(reason)]); } finally { setImporting(false); }
  };
  const remove = async (asset: MediaAsset) => {
    if (!window.confirm(`Remove “${asset.name}” from this project? Your original file is not affected.`)) return;
    setErrors([]);
    try {
      if (beforeRemove && !await beforeRemove()) throw "Save the timeline before removing media.";
      try { await productionApi.deleteAsset(projectId, asset.id, false); }
      catch (reason) {
        if (!errorText(reason).includes("is used by") || !window.confirm(`${errorText(reason).replace(/ \(HTTP \d+\)$/, "")}. Remove it anyway? Those clips will need a new source.`)) throw reason;
        await productionApi.deleteAsset(projectId, asset.id, true);
      }
      await onRemoved(asset);
    } catch (reason) { setErrors([errorText(reason)]); }
  };

  return <div className="media-library">
    <button className="primary-button wide" onClick={() => void importMedia()} disabled={importing || state !== "ready"}>{importing ? "Importing…" : "Import media"}</button>
    <p className="field-hint">Images, video, audio, and SRT subtitles. Files are copied into the project; originals stay where they are.</p>
    {errors.map(error => <p key={error} className="production-note error" role="alert">{error}</p>)}
    {state === "loading" && <p role="status" className="field-hint">Loading media…</p>}
    {state === "error" && <div className="production-note error" role="alert">Media could not be loaded. <button className="secondary-button" onClick={onReload}>Retry</button></div>}
    {state === "ready" && !assets.length && <p className="field-hint">No media in this project yet.</p>}
    <ul className="asset-list">{assets.map(asset => <li key={asset.id} className={asset.available ? "" : "unavailable"}>
      <div className="asset-row" {...(onAdd && asset.available && asset.kind !== "subtitle" ? draggable({ type: "asset", asset }) : {})}>
        <button className="asset-thumb" onClick={() => setOpen(open === asset.id ? null : asset.id)} disabled={!asset.available || asset.kind === "subtitle"} aria-expanded={open === asset.id} aria-label={`Preview ${asset.name}`}>{asset.has_thumbnail ? <img src={mediaUrl(projectId, "thumbnail", asset.id)} alt="" /> : <span>{asset.kind === "subtitle" ? "SRT" : "—"}</span>}</button>
        <div className="asset-info"><strong title={asset.name} dir="auto">{asset.name}</strong><small>{asset.available ? describeAsset(asset) : "File missing. Remove it and import it again."}</small></div>
      </div>
      <div className="asset-actions">{onAdd && <button className="secondary-button" onClick={() => onAdd(asset)} disabled={!asset.available}>{asset.kind === "subtitle" ? "Import entries" : "Add to timeline"}</button>}<button className="text-button" onClick={() => void remove(asset)} aria-label={`Remove ${asset.name}`}>Remove</button></div>
      {open === asset.id && <div className="asset-preview">{asset.kind === "image" ? <img src={mediaUrl(projectId, "asset", asset.id)} alt={asset.name} /> : unplayable === asset.id ? <p className="field-hint">This format can’t be played here, but it can still be rendered.</p> : asset.kind === "video" ? <video controls src={mediaUrl(projectId, "asset", asset.id)} onError={() => setUnplayable(asset.id)} /> : <audio controls src={mediaUrl(projectId, "asset", asset.id)} onError={() => setUnplayable(asset.id)} />}</div>}
    </li>)}</ul>
  </div>;
}

/** The Media Library page: the same library, without a timeline beside it. */
export function MediaLibraryPage({ projectId, onSelectProject, onBack }: { projectId?: number; onSelectProject: (project: Project) => void; onBack: () => void }) {
  const [assets, setAssets] = useState<MediaAsset[]>([]), [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const load = useCallback(() => {
    if (!projectId) return;
    setState("loading");
    productionApi.assets(projectId).then(rows => { setAssets(rows); setState("ready"); }).catch(() => setState("error"));
  }, [projectId]);
  useEffect(load, [load]);
  if (!projectId) return <ProjectPicker eyebrow="MEDIA LIBRARY" action="Open media library" onSelect={onSelectProject} onBack={onBack} />;
  return <section className="content media-page"><div className="content-title-row"><div><div className="eyebrow"><span className="eyebrow-line" /> MEDIA LIBRARY</div><h1>Project media<span className="heading-period">.</span></h1><p className="welcome-subtitle">Files you can use on this project’s production timeline.</p></div><button className="secondary-button" onClick={onBack}>← Projects</button></div>
    <MediaLibrary projectId={projectId} assets={assets} state={state} onReload={load} onImported={added => setAssets(rows => [...[...added].reverse(), ...rows])} onRemoved={asset => setAssets(rows => rows.filter(row => row.id !== asset.id))} />
  </section>;
}
