import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { Clip, EngineStatus, FontFamily, MediaAsset, ProductionSources, RenderJob, SourceScene, Timeline, TimelineContent, TimelineSummary } from "../../types/production";
import type { Project } from "../../types/project";
import { PickTemplate, SaveTemplate } from "../templates/TemplateDialogs";
import { projectApi } from "../projects/projectApi";
import { ChaptersPanel } from "./ChaptersPanel";
import { createClock } from "./clock";
import type { DragItem } from "./dragItem";
import { insertMapSequence, joinWithDefaults, withDefaults } from "./editModel";
import { EffectsPanel } from "./EffectsPanel";
import { Inspector } from "./Inspector";
import { MediaLibrary } from "./MediaLibrary";
import { MixerPanel } from "./MixerPanel";
import { PreviewStage } from "./PreviewStage";
import { errorText, formatTime, mediaUrl, productionApi } from "./productionApi";
import { ProjectPicker } from "./ProjectPicker";
import { isActive, RenderPanel } from "./RenderPanel";
import { useShortcuts } from "./shortcuts";
import { MapsPanel, StoryboardPanel, SubtitlePanel } from "./SourcePanels";
import { assetClip, contentDuration, findClip, freeStart, insertClips, insertCues, insertScenes, mapClip, narrationClip, sceneClip, trackEnd, trackFor } from "./timelineModel";
import { TimelineView } from "./TimelineView";
import { TitlesPanel } from "./TitlePanels";
import { textClip } from "./titles";
import { useEditing } from "./useEditing";
import { useTimeline } from "./useTimeline";
import "../templates/templates.css";
import "./production.css";

const TABS = ["Media", "Storyboard", "Maps", "Titles", "Subtitles", "Audio", "Chapters"] as const, SIDES = ["Clip", "Effects", "Export"] as const;
const PREVIEW_MS = 10_000;
const SAVE_LABELS = { saved: "All changes saved", dirty: "Unsaved changes", saving: "Saving…", error: "Not saved" };
type Props = { projectId?: number; render: RenderJob | null; onRender: (job: RenderJob) => void; onSelectProject: (project: Project) => void; onBack: () => void };

export function ProductionWorkspace({ projectId, onSelectProject, onBack, ...rest }: Props) {
  if (!projectId) return <ProjectPicker eyebrow="VIDEO PRODUCTION" action="Open production" onSelect={onSelectProject} onBack={onBack} />;
  return <Editor projectId={projectId} onBack={onBack} {...rest} />;
}

function Editor({ projectId, render, onRender, onBack }: { projectId: number; render: RenderJob | null; onRender: (job: RenderJob) => void; onBack: () => void }) {
  const timeline = useTimeline(projectId), { content, commit, save, open, defaults } = timeline;
  const [clock] = useState(createClock);
  const [project, setProject] = useState<Project | null>(null), [phase, setPhase] = useState<"loading" | "ready" | "error">("loading"), [notice, setNotice] = useState<{ text: string; error?: boolean } | null>(null);
  const [assets, setAssets] = useState<MediaAsset[]>([]), [sources, setSources] = useState<ProductionSources>({ storyboards: [], geo_scenes: [] }), [timelines, setTimelines] = useState<TimelineSummary[]>([]), [engine, setEngine] = useState<EngineStatus | null>(null), [renders, setRenders] = useState<RenderJob[]>([]), [fonts, setFonts] = useState<FontFamily[]>([]);
  const [tab, setTab] = useState<(typeof TABS)[number]>("Media"), [side, setSide] = useState<(typeof SIDES)[number]>("Clip"), [selected, setSelected] = useState<string | null>(null), [draft, setDraft] = useState<TimelineContent | null>(null), [viewing, setViewing] = useState<RenderJob | null>(null), [dialog, setDialog] = useState<"pick" | "save" | null>(null);
  const [version] = useState(() => Date.now()), previewJob = useRef<number | null>(null);
  const assetMap = useMemo(() => new Map(assets.map(asset => [asset.id, asset])), [assets]);
  const moving = useMemo(() => new Set(sources.geo_scenes.filter(map => map.camera_ms).map(map => map.id)), [sources]);
  const active = render?.project_id === projectId && isActive(render) ? render : null;

  const load = useCallback(async () => {
    setPhase("loading");
    try {
      const [details, media, material, rows, jobs] = await Promise.all([projectApi.get(projectId), productionApi.assets(projectId), productionApi.sources(projectId), productionApi.timelines(projectId), productionApi.renders(projectId)]);
      setProject(details); setAssets(media); setSources(material); setTimelines(rows); setRenders(jobs);
      open(rows.length ? await productionApi.timeline(projectId, rows[0].id) : null);
      const running = jobs.find(isActive);
      if (running) onRender(running);
      setPhase("ready");
    } catch (reason) { setNotice({ text: errorText(reason), error: true }); setPhase("error"); }
  }, [projectId, open, onRender]);
  const checkEngine = useCallback(() => { productionApi.engine(projectId).then(setEngine).catch(reason => setEngine({ available: false, version: null, missing: [], message: errorText(reason) })); }, [projectId]);
  useEffect(() => { void load(); checkEngine(); productionApi.fonts(projectId).then(rows => setFonts(rows ?? [])).catch(() => { /* Titles still work with the font they have. */ }); }, [load, checkEngine, projectId]);
  useEffect(() => () => clock.pause(), [clock]);
  const duration = content ? contentDuration(content) : 0;
  // Before the timeline is shown, so that a seek made right away is not cut to the old length.
  useLayoutEffect(() => clock.setDuration(duration), [clock, duration]);

  // A watched render that ends refreshes the list, and an exact preview opens by itself.
  useEffect(() => {
    if (!render || render.project_id !== projectId || isActive(render)) return;
    productionApi.renders(projectId).then(setRenders).catch(() => { /* The next action reports a lost connection. */ });
    if (previewJob.current === render.id) { previewJob.current = null; if (render.status === "completed") { clock.pause(); setViewing(render); } else if (render.status === "failed") setNotice({ text: render.error ?? "The preview could not be rendered.", error: true }); }
  }, [render?.id, render?.status, projectId, clock]);

  const select = (uid: string | null) => { setSelected(uid); if (uid) setSide(current => current === "Export" ? "Clip" : current); };
  const editing = useEditing({ content, assets: assetMap, defaults, clock, selected, commit, select });
  useShortcuts({ clock, editing, fps: content?.export_settings.fps ?? 30, duration, undo: timeline.undo, redo: timeline.redo, save: () => void save(), enabled: phase === "ready" && content !== null && !viewing });
  const attempt = async (task: () => Promise<void>) => { setNotice(null); try { await task(); } catch (reason) { setNotice({ text: errorText(reason), error: true }); } };
  const createTimeline = () => attempt(async () => {
    if (!await save()) return;
    const row = await productionApi.createTimeline(projectId, timelines.length ? `Timeline ${timelines.length + 1}` : "Main timeline");
    setTimelines(rows => [...rows, row]); setSelected(null); clock.seek(0); open(row);
  });
  const addFromTemplate = (row: Timeline) => {
    setDialog(null); setTimelines(rows => [...rows, row]); setSelected(null); clock.pause(); open(row); clock.seek(0);
    // The template's maps are new material in this project.
    productionApi.sources(projectId).then(setSources).catch(reason => setNotice({ text: errorText(reason), error: true }));
  };
  const saveAsTemplate = () => attempt(async () => { if (await save()) setDialog("save"); });
  const pickTemplate = () => attempt(async () => { if (await save()) setDialog("pick"); });
  const switchTimeline = (id: number) => attempt(async () => { if (!await save()) return; const row = await productionApi.timeline(projectId, id); setSelected(null); clock.pause(); open(row); clock.seek(0); });
  const deleteTimeline = () => { if (timeline.id !== null && window.confirm(`Delete the timeline “${content?.name}”? Media and finished videos are kept.`)) void attempt(async () => {
    await productionApi.deleteTimeline(projectId, timeline.id!);
    const rest = timelines.filter(row => row.id !== timeline.id);
    setTimelines(rest); setSelected(null); open(rest.length ? await productionApi.timeline(projectId, rest[0].id) : null);
  }); };
  const reload = () => attempt(async () => { if (timeline.id !== null) open(await productionApi.timeline(projectId, timeline.id)); });

  /** The selected picture track, unless it holds titles, which belong above the pictures. */
  const pictureTrack = () => { const found = content && findClip(content, selected); return found && found.clip.kind !== "text" ? found.track.uid : null; };
  /** Pictures go after the last one; sounds start at the playhead. */
  const place = (kind: "visual" | "audio", clips: Clip[], role?: "narration") => {
    if (!content) return;
    const [next, uid] = trackFor(content, kind, pictureTrack(), role), track = next.tracks.find(item => item.uid === uid)!;
    const placed = insertClips(next, uid, kind === "visual" ? withDefaults(clips, defaults, assetMap) : clips, kind === "visual" ? trackEnd(track) : Math.round(clock.time()));
    commit(kind === "visual" ? joinWithDefaults(placed, clips.map(clip => clip.uid), defaults) : placed);
    if (clips[0]) select(clips[0].uid);
  };
  const importCues = (asset: MediaAsset) => attempt(async () => {
    const { cues, adjusted } = await productionApi.cues(projectId, asset.id);
    if (!content) return;
    const result = insertCues(content, cues);
    commit(result.content); setTab("Subtitles");
    const skipped = cues.length - result.added;
    setNotice({ text: `${result.added} subtitle ${result.added === 1 ? "entry" : "entries"} added.${skipped ? ` ${skipped} skipped because they overlap existing subtitles.` : ""}${adjusted ? ` ${adjusted} overlapping ${adjusted === 1 ? "entry was" : "entries were"} adjusted.` : ""}` });
  });
  const addAsset = (asset: MediaAsset) => { if (asset.kind === "subtitle") void importCues(asset); else place(asset.kind === "audio" ? "audio" : "visual", [assetClip(asset)]); };
  const addScenes = (scenes: SourceScene[], narration: boolean) => { if (content) commit(insertScenes(content, scenes, { visualTrack: pictureTrack(), narration })); };
  /** Dropped material goes to the free place closest to the pointer. */
  const dropItem = (item: DragItem, trackUid: string, time: number) => {
    const track = content?.tracks.find(row => row.uid === trackUid);
    if (!content || !track) return;
    const plain = item.type === "asset" ? assetClip(item.asset) : item.type === "scene" ? sceneClip(item.scene) : item.type === "map" ? mapClip(item.map) : textClip(item.preset);
    const [clip] = track.kind === "visual" ? withDefaults([plain], defaults, assetMap) : [plain];
    commit(joinWithDefaults(insertClips(content, trackUid, [clip], freeStart(track, time, clip.duration_ms)), clip.kind === "text" || track.kind !== "visual" ? [] : [clip.uid], defaults)); select(clip.uid);
  };

  const start = async (preview: boolean) => {
    if (timeline.id === null) return;
    if (!await save()) throw "Save the timeline before rendering.";
    const from = Math.round(Math.min(clock.time(), Math.max(0, duration - 1000))), job = await productionApi.render(projectId, timeline.id, preview ? { startMs: from, endMs: Math.min(duration, from + PREVIEW_MS) } : undefined);
    if (preview) previewJob.current = job.id;
    setRenders(rows => [job, ...rows]); onRender(job);
  };

  if (phase !== "ready") return <section className="content">{phase === "loading" ? <p role="status" className="welcome-subtitle">Loading production workspace…</p> : <div className="inline-error" role="alert"><span>{notice?.text}</span><button className="secondary-button" onClick={() => void load()}>Retry</button></div>}</section>;
  const errors = timeline.issues.filter(issue => issue.severity === "error").length;

  return <section className="content production">
    <header className="production-head"><div><div className="eyebrow"><span className="eyebrow-line" /> VIDEO PRODUCTION</div><h1 dir="auto">{project?.name}<span className="heading-period">.</span></h1></div>
      <div className="production-controls">
        {content && <><label className="form-field"><span>Timeline</span><select value={timeline.id ?? ""} onChange={event => void switchTimeline(Number(event.target.value))}>{timelines.map(row => <option key={row.id} value={row.id}>{row.id === timeline.id ? content.name : row.name}</option>)}</select></label><TimelineName name={content.name} onChange={name => { commit({ ...content, name }); setTimelines(rows => rows.map(row => row.id === timeline.id ? { ...row, name } : row)); }} /></>}
        <button className="secondary-button" onClick={() => void createTimeline()}>New timeline</button><button className="secondary-button" onClick={() => void pickTemplate()}>From template…</button>{content && <button className="secondary-button" onClick={() => void saveAsTemplate()}>Save as template…</button>}{content && <button className="secondary-button" onClick={deleteTimeline}>Delete</button>}<button className="secondary-button" onClick={onBack}>← Project</button>
      </div></header>
    {notice && <div className={notice.error ? "inline-error" : "content-success"} role={notice.error ? "alert" : "status"}><span>{notice.text}</span><button className="secondary-button" onClick={() => setNotice(null)}>Dismiss</button></div>}
    {timeline.state === "error" && <div className="inline-error" role="alert"><span>Changes not saved: {timeline.error}</span><span className="notice-actions"><button className="secondary-button" onClick={() => void save()}>Try again</button><button className="secondary-button" onClick={() => void reload()}>Discard and reload</button></span></div>}

    {!content ? <div className="projects-empty"><h2>Start a production timeline</h2><p>Arrange media, storyboard scenes, maps, titles, narration, and music, then render them as a video.</p><button className="primary-button" onClick={() => void createTimeline()}>Create timeline</button><button className="secondary-button" onClick={() => void pickTemplate()}>Start from a template…</button></div> : <>
      <div className="production-grid">
        <aside className="production-panel"><nav className="panel-tabs" aria-label="Timeline material">{TABS.map(item => <button key={item} className={tab === item ? "selected" : ""} aria-pressed={tab === item} onClick={() => setTab(item)}>{item}</button>)}</nav><div className="panel-body">
          {tab === "Media" && <MediaLibrary projectId={projectId} assets={assets} state="ready" onReload={() => void load()} onAdd={addAsset} onImported={added => setAssets(rows => [...[...added].reverse(), ...rows])} beforeRemove={save} onRemoved={async asset => { setAssets(rows => rows.filter(row => row.id !== asset.id)); await reload(); }} />}
          {tab === "Storyboard" && <StoryboardPanel projectId={projectId} sources={sources} version={version} onAddScenes={addScenes} onAddNarration={scene => place("audio", scene.narration.map(item => narrationClip(scene, item)), "narration")} />}
          {tab === "Maps" && <MapsPanel projectId={projectId} sources={sources} version={version} onAdd={map => place("visual", [mapClip(map)])} onAddSequence={(maps, options) => commit(insertMapSequence(content, maps, { ...options, visualTrack: pictureTrack() }))} onLabel={name => editing.title("location", clock.time(), name)} />}
          {tab === "Titles" && <TitlesPanel onAdd={preset => editing.title(preset)} />}
          {tab === "Audio" && <MixerPanel content={content} onCommit={commit} />}
          {tab === "Chapters" && <ChaptersPanel clock={clock} content={content} onCommit={commit} onSelectClip={select} />}
          {tab === "Subtitles" && <SubtitlePanel clock={clock} content={content} assets={assetMap} selected={selected} onCommit={commit} onSelect={setSelected} onImport={asset => void importCues(asset)} />}
        </div></aside>
        <div className="production-center">
          {viewing ? <div className="stage-column"><div className="stage-frame"><video className="render-player" controls autoPlay src={mediaUrl(projectId, "render", viewing.id, viewing.finished_at ?? 0)} aria-label="Rendered video" /></div><div className="transport"><span>{viewing.kind === "preview" ? `Exact preview from ${formatTime(viewing.settings.start_ms, true)}` : viewing.settings.timeline_name}</span><button className="secondary-button" onClick={() => setViewing(null)}>Back to editing</button></div></div>
            : <PreviewStage clock={clock} content={draft ?? content} assets={assetMap} projectId={projectId} aspectRatio={project?.aspect_ratio ?? "16:9"} version={version} fonts={fonts} moving={moving} />}
          <div className="edit-bar"><button className="secondary-button" onClick={timeline.undo} disabled={!timeline.canUndo}>Undo</button><button className="secondary-button" onClick={timeline.redo} disabled={!timeline.canRedo}>Redo</button><button className="secondary-button" onClick={() => void save()} disabled={timeline.state === "saved" || timeline.state === "saving"}>Save</button><span className={`save-state ${timeline.state}`} role="status">{SAVE_LABELS[timeline.state]}</span>
            <button className="secondary-button push" disabled={!duration || errors > 0 || Boolean(active) || engine?.available !== true} title="Render the next 10 seconds with FFmpeg" onClick={() => void attempt(() => start(true))}>{active?.kind === "preview" ? `Preview ${Math.round(active.progress)}%` : "Exact preview"}</button></div>
        </div>
        <aside className="production-panel"><nav className="panel-tabs" aria-label="Settings">{SIDES.map(item => <button key={item} className={side === item ? "selected" : ""} aria-pressed={side === item} onClick={() => setSide(item)}>{item}{item === "Export" && errors > 0 && <i className="issue-dot" title={`${errors} to fix`} />}</button>)}</nav><div className="panel-body">
          {side === "Clip" ? <Inspector content={content} assets={assetMap} issues={timeline.issues} fonts={fonts} selected={selected} onCommit={commit} onSelect={select} />
            : side === "Effects" ? editing.found?.track.kind === "visual" ? <fieldset className="plain" disabled={editing.locked}><EffectsPanel clip={editing.found.clip} copied={editing.copied} onCopy={editing.setCopied} onApplyColor={() => editing.applyColor(editing.found!.clip.effects)} onChange={(effects, merge) => editing.setEffects(editing.found!.clip.uid, effects, merge)} /></fieldset> : <div className="inspector-empty"><h2>Effects</h2><p>Select a picture, map, or title on the timeline to change its size, movement, and colors.</p></div>
            : <RenderPanel projectId={projectId} engine={engine} settings={content.export_settings} issues={timeline.issues} renders={renders} active={active} hasTimeline={duration > 0} onSettings={export_settings => commit({ ...content, export_settings })} onRender={() => start(false)} onCancelled={job => { onRender(job); }} onSelectClip={select} onView={job => { clock.pause(); setViewing(job); }} onDeleted={job => { setRenders(rows => rows.filter(row => row.id !== job.id)); if (viewing?.id === job.id) setViewing(null); }} onRetryEngine={checkEngine} />}
        </div></aside>
      </div>
      <TimelineView clock={clock} content={draft ?? content} assets={assetMap} issues={timeline.issues} projectId={projectId} version={version} selected={selected} editing={editing} onSelect={select} onDraft={setDraft} onDropItem={dropItem} onCommit={next => { setDraft(null); commit(next); }} />
    </>}
    {dialog === "pick" && <PickTemplate projectId={projectId} aspectRatio={project?.aspect_ratio ?? "16:9"} onAdded={addFromTemplate} onClose={() => setDialog(null)} />}
    {dialog === "save" && timeline.id !== null && content && <SaveTemplate projectId={projectId} timelineId={timeline.id} name={content.name} onSaved={name => { setDialog(null); setNotice({ text: `“${name}” saved to your templates.` }); }} onClose={() => setDialog(null)} />}
  </section>;
}

function TimelineName({ name, onChange }: { name: string; onChange: (name: string) => void }) {
  const [text, setText] = useState(name);
  useEffect(() => setText(name), [name]);
  const apply = () => { const next = text.trim(); if (!next) setText(name); else if (next !== name) onChange(next); };
  return <label className="form-field"><span>Name</span><input value={text} maxLength={200} onChange={event => setText(event.target.value)} onBlur={apply} onKeyDown={event => { if (event.key === "Enter") event.currentTarget.blur(); }} /></label>;
}
