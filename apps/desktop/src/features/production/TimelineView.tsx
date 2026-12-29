import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react";
import type { Chapter, Clip, Issue, TimelineContent, Track, TrackKind } from "../../types/production";
import { useTime, type Clock } from "./clock";
import { ContextMenu, type MenuItem, type MenuState } from "./ContextMenu";
import { Glyph } from "./controls";
import { accepts, draggedItem, type DragItem } from "./dragItem";
import { canSplit } from "./editModel";
import { hasEffects, isMoving } from "./effects";
import { formatTime, mediaUrl } from "./productionApi";
import { isTyping, SHORTCUTS } from "./shortcuts";
import { addTrack, clipEnd, contentDuration, findClip, isTouching, moveClip, snap, snapMove, trimEnd, trimStart, updateTrack, type AssetMap } from "./timelineModel";
import type { Editing } from "./useEditing";

const STEPS = [100, 250, 500, 1000, 2000, 5000, 10_000, 15_000, 30_000, 60_000, 120_000, 300_000, 600_000, 1_800_000];
const MIN_SCALE = 0.0001, MAX_SCALE = 0.4; // Pixels per millisecond.
const LABEL_WIDTH = 148, SNAP_PX = 8;
const GRIDS: [string, string][] = [["0", "No grid"], ["frame", "Frames"], ["500", "0.5 s"], ["1000", "1 s"], ["5000", "5 s"], ["10000", "10 s"]];
type Drag = { uid: string; mode: "move" | "start" | "end"; originX: number; original: TimelineContent; clip: Clip; moved: boolean };

export function TimelineView({ clock, content, assets, issues, projectId, version, selected, editing, onSelect, onDraft, onCommit, onDropItem }: {
  clock: Clock; content: TimelineContent; assets: AssetMap; issues: Issue[]; projectId: number; version: number; selected: string | null; editing: Editing;
  onSelect: (uid: string | null) => void; onDraft: (content: TimelineContent | null) => void; onCommit: (content: TimelineContent) => void; onDropItem: (item: DragItem, trackUid: string, time: number) => void;
}) {
  const scroller = useRef<HTMLDivElement>(null), drag = useRef<Drag | null>(null), draft = useRef<TimelineContent | null>(null);
  const [scale, setScale] = useState(0.05), [view, setView] = useState({ left: 0, width: 1200 });
  const [snapping, setSnapping] = useState(true), [grid, setGrid] = useState("0"), [menu, setMenu] = useState<MenuState | null>(null), [drop, setDrop] = useState<{ track: string; time: number } | null>(null), [help, setHelp] = useState(false);
  const tolerance = snapping ? SNAP_PX / scale : 0, gridMs = grid === "frame" ? 1000 / content.export_settings.fps : Number(grid);
  const duration = contentDuration(content), width = Math.max(view.width - LABEL_WIDTH, (duration + 10_000) * scale + 200);
  const problemClips = useMemo(() => new Map(issues.filter(issue => issue.clip_uid).map(issue => [issue.clip_uid, issue])), [issues]);
  // The top picture layer is listed first, as it covers the ones below it.
  const rows = useMemo(() => [...content.tracks.filter(track => track.kind === "visual").reverse(), ...content.tracks.filter(track => track.kind === "subtitle"), ...content.tracks.filter(track => track.kind === "audio")], [content.tracks]);

  useEffect(() => {
    const element = scroller.current;
    if (!element) return;
    const measure = () => setView({ left: element.scrollLeft, width: element.clientWidth || 1200 });
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  // A clip that was just added or picked from a list may be outside the visible part.
  useEffect(() => {
    const element = scroller.current, clip = findClip(content, selected)?.clip;
    if (!element || !clip) return;
    const left = clip.start_ms * scale, width = element.clientWidth - LABEL_WIDTH;
    if (width > 0 && (left > element.scrollLeft + width || clipEnd(clip) * scale < element.scrollLeft)) element.scrollLeft = Math.max(0, left - 60);
  }, [selected]);

  const closeMenu = useCallback(() => setMenu(null), []);
  const zoom = (next: number, anchor = clock.time()) => {
    const element = scroller.current, bounded = Math.max(MIN_SCALE, Math.min(MAX_SCALE, next));
    if (element) { const offset = anchor * scale - element.scrollLeft; requestAnimationFrame(() => { element.scrollLeft = Math.max(0, anchor * bounded - offset); }); }
    setScale(bounded);
  };
  const fit = () => { setScale(Math.max(MIN_SCALE, Math.min(MAX_SCALE, (view.width - LABEL_WIDTH - 30) / Math.max(1000, duration)))); if (scroller.current) scroller.current.scrollLeft = 0; };

  // Ctrl and the mouse wheel zoom around the pointer. React listens passively, which would let the page zoom too.
  const latestZoom = useRef(zoom);
  latestZoom.current = zoom;
  const live = useRef({ scale, view });
  live.current = { scale, view };
  useEffect(() => {
    const element = scroller.current!;
    const onWheel = (event: WheelEvent) => {
      if (!event.ctrlKey) return;
      event.preventDefault();
      const time = Math.max(0, (event.clientX - element.getBoundingClientRect().left - LABEL_WIDTH + element.scrollLeft) / live.current.scale);
      latestZoom.current(live.current.scale * Math.exp(-event.deltaY / 400), time);
    };
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (isTyping(event) || event.ctrlKey || event.altKey || event.metaKey) return;
      if (event.key === "+" || event.key === "=") latestZoom.current(live.current.scale * 1.5); else if (event.key === "-") latestZoom.current(live.current.scale / 1.5); else if (event.key.toLowerCase() === "n") setSnapping(value => !value); else return;
      event.preventDefault();
    };
    element.addEventListener("wheel", onWheel, { passive: false }); window.addEventListener("keydown", onKey);
    return () => { element.removeEventListener("wheel", onWheel); window.removeEventListener("keydown", onKey); };
  }, []);

  const timeAt = (clientX: number) => {
    const element = scroller.current!;
    return Math.max(0, (clientX - element.getBoundingClientRect().left - LABEL_WIDTH + element.scrollLeft) / scale);
  };
  const scrub = (event: PointerEvent<HTMLElement>) => {
    if (event.type === "pointerdown") event.currentTarget.setPointerCapture?.(event.pointerId);
    if (event.buttons & 1) clock.seek(snap(content, timeAt(event.clientX), tolerance, [], undefined, gridMs));
  };

  const begin = (event: PointerEvent, clip: Clip, mode: Drag["mode"]) => {
    if (event.button !== 0) return;
    event.stopPropagation();
    (event.currentTarget as HTMLElement).setPointerCapture?.(event.pointerId);
    if (!findClip(content, clip.uid)?.track.locked) drag.current = { uid: clip.uid, mode, originX: event.clientX, original: content, clip, moved: false };
    onSelect(clip.uid);
  };
  const during = (event: PointerEvent) => {
    const state = drag.current;
    if (!state || (!state.moved && Math.abs(event.clientX - state.originX) < 3 && state.mode !== "move")) return;
    const delta = (event.clientX - state.originX) / scale, marks = [clock.time()];
    const trackUid = state.mode === "move" ? document.elementsFromPoint?.(event.clientX, event.clientY).map(item => (item as HTMLElement).dataset.track).find(Boolean) : undefined;
    if (!state.moved && Math.abs(event.clientX - state.originX) < 3 && (!trackUid || state.original.tracks.some(track => track.uid === trackUid && track.clips.some(item => item.uid === state.uid)))) return;
    state.moved = true;
    if (state.mode === "move") {
      draft.current = moveClip(state.original, state.uid, snapMove(state.original, state.clip, state.clip.start_ms + delta, tolerance, marks, gridMs), trackUid);
    } else {
      const edge = state.mode === "start" ? state.clip.start_ms : clipEnd(state.clip), wanted = snap(state.original, edge + delta, tolerance, marks, state.uid, gridMs);
      draft.current = (state.mode === "start" ? trimStart : trimEnd)(state.original, state.uid, wanted, assets);
    }
    onDraft(draft.current);
  };
  const finish = (cancelled: boolean) => {
    const state = drag.current;
    drag.current = null;
    if (state?.moved && draft.current && !cancelled) onCommit(draft.current); else onDraft(null);
    draft.current = null;
  };
  const onKey = (event: KeyboardEvent, clip: Clip) => {
    const step = event.shiftKey ? 1000 : 100, direction = event.key === "ArrowLeft" ? -1 : event.key === "ArrowRight" ? 1 : 0;
    if (direction) { event.preventDefault(); onCommit(event.altKey ? trimEnd(content, clip.uid, clipEnd(clip) + direction * step, assets) : moveClip(content, clip.uid, clip.start_ms + direction * step)); }
    if (event.key === "Delete" || event.key === "Backspace") { event.preventDefault(); editing.remove(clip.uid, event.shiftKey); }
  };
  const openMenu = (event: MouseEvent, label: string, items: MenuItem[]) => {
    event.preventDefault(); event.stopPropagation();
    // The keyboard's menu key gives no pointer position.
    const box = event.currentTarget.getBoundingClientRect();
    setMenu({ x: event.clientX || box.left + 12, y: event.clientY || box.bottom, label, items });
  };
  const dragOver = (event: DragEvent, track: Track) => {
    const item = draggedItem();
    if (!item || !accepts(track, item)) { if (drop) setDrop(null); return; }
    event.preventDefault(); event.dataTransfer.dropEffect = "copy";
    const time = snap(content, timeAt(event.clientX), tolerance, [clock.time()], undefined, gridMs);
    if (drop?.track !== track.uid || drop.time !== time) setDrop({ track: track.uid, time });
  };
  const dropped = (event: DragEvent, track: Track) => { const item = draggedItem(); if (item && drop && accepts(track, item)) { event.preventDefault(); onDropItem(item, track.uid, Math.round(drop.time)); } setDrop(null); };

  const step = STEPS.find(value => value * scale >= 64) ?? STEPS[STEPS.length - 1];
  const from = Math.max(0, view.left / scale - step), until = (view.left + view.width) / scale + step;
  const ticks: number[] = [];
  for (let time = Math.floor(from / step) * step; time <= Math.min(until, width / scale); time += step) ticks.push(time);

  const { found, locked } = editing;

  return <section className="timeline" aria-label="Production timeline">
    <div className="timeline-toolbar">
      <div className="timeline-add"><span>Add track</span>{(["visual", "audio", "subtitle"] as TrackKind[]).map(kind => <button key={kind} className="secondary-button" onClick={() => onCommit(addTrack(content, kind))}>+ {{ visual: "Video", audio: "Audio", subtitle: "Subtitles" }[kind]}</button>)}</div>
      <div className="timeline-tools" role="group" aria-label="Clip tools"><SplitButton clock={clock} clip={locked ? null : found!.clip} onSplit={() => editing.split()} /><button className="secondary-button" disabled={locked} title="Duplicate (Ctrl+D)" onClick={() => editing.duplicate()}>Duplicate</button><button className="secondary-button" disabled={locked} title="Remove the clip and close the gap (Shift+Delete)" onClick={() => editing.remove(undefined, true)}>Remove and close gap</button></div>
      <div className="timeline-snap"><button className="secondary-button" aria-pressed={snapping} title="Snap to clips, chapters, the playhead, and the grid (N)" onClick={() => setSnapping(!snapping)}>Snap</button><select aria-label="Snap grid" value={grid} disabled={!snapping} onChange={event => setGrid(event.target.value)}>{GRIDS.map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></div>
      <div className="timeline-zoom"><button className="secondary-button" onClick={() => zoom(scale / 1.5)} aria-label="Zoom out">−</button><input type="range" aria-label="Timeline zoom" min={Math.log(MIN_SCALE)} max={Math.log(MAX_SCALE)} step={0.05} value={Math.log(scale)} onChange={event => zoom(Math.exp(Number(event.target.value)))} /><button className="secondary-button" onClick={() => zoom(scale * 1.5)} aria-label="Zoom in">+</button><button className="secondary-button" onClick={fit}>Fit</button></div>
    </div>
    <div className="timeline-scroll" ref={scroller} onScroll={event => setView({ left: event.currentTarget.scrollLeft, width: event.currentTarget.clientWidth || 1200 })}>
      <div className="timeline-body" style={{ width: width + LABEL_WIDTH }}>
        <div className="timeline-top">{content.chapters.length > 0 && <div className="timeline-row chapter-row"><div className="track-label">Chapters</div><div className="chapter-lane">{content.chapters.map((chapter, index) => <ChapterFlag key={chapter.uid} chapter={chapter} left={chapter.start_ms * scale} width={((content.chapters[index + 1]?.start_ms ?? Math.max(duration, chapter.start_ms)) - chapter.start_ms) * scale} onSeek={() => clock.seek(chapter.start_ms)} />)}</div></div>}
        <div className="timeline-row ruler-row"><div className="track-label">Time</div>
          <div className="ruler" data-testid="ruler" onPointerDown={scrub} onPointerMove={scrub}>{ticks.map(time => <span key={time} style={{ left: time * scale }}>{formatTime(time, step < 1000)}</span>)}</div>
        </div></div>
        {!rows.length && <p className="timeline-empty">Add a track to start arranging clips.</p>}
        {rows.map(track => <div className={`timeline-row ${track.kind}${track.hidden ? " hidden-track" : ""}${track.locked ? " locked-track" : ""}`} key={track.uid}>
          <TrackLabel track={track} content={content} onCommit={onCommit} onRemove={() => editing.confirmRemoveTrack(track)} onMenu={event => openMenu(event, `Options for ${track.name}`, editing.trackMenu(track))} />
          <div className="lane" data-track={track.uid} role="list" aria-label={`${track.name} track`} onPointerDown={event => { if (event.target === event.currentTarget) { onSelect(null); scrub(event); } }}
            onDragOver={event => dragOver(event, track)} onDragLeave={() => setDrop(null)} onDrop={event => dropped(event, track)} onContextMenu={event => openMenu(event, "Timeline options", editing.laneMenu(timeAt(event.clientX)))}>
            {drop?.track === track.uid && <i className="drop-mark" style={{ left: drop.time * scale }} />}
            {track.clips.map((clip, index) => {
              if (clipEnd(clip) < from || clip.start_ms > until) return null;
              const asset = clip.asset_id === null ? null : assets.get(clip.asset_id), issue = problemClips.get(clip.uid), size = Math.max(4, clip.duration_ms * scale);
              const art = asset?.has_thumbnail ? mediaUrl(projectId, "thumbnail", asset.id) : clip.kind === "geo_scene" && clip.geo_scene_id ? mediaUrl(projectId, "geo", clip.geo_scene_id, version) : clip.kind === "storyboard_scene" && clip.storyboard_scene_id && !asset ? mediaUrl(projectId, "storyboard", clip.storyboard_scene_id, version) : null;
              const name = clip.kind === "subtitle" || clip.kind === "text" ? clip.text : clip.label;
              return <div key={clip.uid} role="listitem" tabIndex={0} aria-label={`${name}, ${formatTime(clip.start_ms, true)} to ${formatTime(clipEnd(clip), true)}`} aria-current={selected === clip.uid ? "true" : undefined} title={issue?.message ?? name}
                className={`clip kind-${clip.kind}${selected === clip.uid ? " selected" : ""}${issue ? ` has-${issue.severity}` : ""}${clip.muted ? " muted" : ""}`} style={{ left: clip.start_ms * scale, width: size }}
                onPointerDown={event => begin(event, clip, "move")} onPointerMove={during} onPointerUp={() => finish(false)} onPointerCancel={() => finish(true)} onKeyDown={event => onKey(event, clip)} onFocus={() => onSelect(clip.uid)} onContextMenu={event => { onSelect(clip.uid); openMenu(event, "Clip options", editing.clipMenu(clip, track)); }}>
                {art && size > 46 && <img src={art} alt="" draggable={false} />}
                {clip.crossfade_ms > 0 && <i className={`fade-mark cross${isTouching(track.clips[index - 1], clip) ? "" : " broken"}`} style={{ width: clip.crossfade_ms * scale }} title={clip.effects.transition === "dissolve" ? "Dissolve" : "Crossfade"} />}
                {clip.fade_in_ms > 0 && <i className="fade-mark in" style={{ width: clip.fade_in_ms * scale }} title="Fade in" />}
                {clip.fade_out_ms > 0 && <i className="fade-mark out" style={{ width: clip.fade_out_ms * scale }} title="Fade out" />}
                {size > 24 && <span dir="auto">{name}</span>}
                {size > 60 && hasEffects(clip.effects) && <em className="effect-mark" title={isMoving(clip.effects) ? "Zoom or pan" : "Effects"}>{isMoving(clip.effects) ? "⤢" : "fx"}</em>}
                <b className="handle left" data-testid={`trim-start-${clip.uid}`} onPointerDown={event => begin(event, clip, "start")} /><b className="handle right" data-testid={`trim-end-${clip.uid}`} onPointerDown={event => begin(event, clip, "end")} />
              </div>;
            })}
          </div>
        </div>)}
        <Playhead clock={clock} scale={scale} scroller={scroller} />
      </div>
    </div>
    <div className="timeline-help"><span>Drag clips to move them and their edges to trim. Right-click for more. Drag material here from the panels.</span><button className="text-button" aria-expanded={help} onClick={() => setHelp(!help)}>Keyboard shortcuts</button></div>
    {help && <dl className="shortcut-list">{SHORTCUTS.map(([keys, action]) => <div key={keys}><dt>{keys}</dt><dd>{action}</dd></div>)}</dl>}
    {menu && <ContextMenu menu={menu} onClose={closeMenu} />}
  </section>;
}

function SplitButton({ clock, clip, onSplit }: { clock: Clock; clip: Clip | null; onSplit: () => void }) {
  const time = useTime(clock);
  return <button className="secondary-button" disabled={!clip || !canSplit(clip, time)} title="Split the selected clip at the playhead (S)" onClick={onSplit}>Split</button>;
}

function ChapterFlag({ chapter, left, width, onSeek }: { chapter: Chapter; left: number; width: number; onSeek: () => void }) {
  return <button className="chapter-flag" style={{ left, width: Math.max(14, width - 2) }} title={chapter.title} aria-label={`Go to chapter ${chapter.title}`} onClick={onSeek}><span dir="auto">{chapter.title}</span></button>;
}

function TrackLabel({ track, content, onCommit, onRemove, onMenu }: { track: Track; content: TimelineContent; onCommit: (content: TimelineContent) => void; onRemove: () => void; onMenu: (event: MouseEvent) => void }) {
  const [name, setName] = useState(track.name);
  useEffect(() => setName(track.name), [track.name]);
  const save = () => { const next = name.trim().slice(0, 120); if (!next) setName(track.name); else if (next !== track.name) onCommit(updateTrack(content, track.uid, { name: next })); };
  const toggle = (key: "hidden" | "muted" | "locked", icon: Parameters<typeof Glyph>[0]["name"], action: string) => <button aria-pressed={track[key]} aria-label={`${action} ${track.name}`} title={`${action} track`} onClick={() => onCommit(updateTrack(content, track.uid, { [key]: !track[key] }))}><Glyph name={icon} /></button>;
  return <div className="track-label" onContextMenu={onMenu}><input aria-label={`Name of ${track.name}`} value={name} maxLength={120} onChange={event => setName(event.target.value)} onBlur={save} onKeyDown={event => { if (event.key === "Enter") event.currentTarget.blur(); }} />
    <div>{track.kind !== "audio" && toggle("hidden", track.hidden ? "eyeOff" : "eye", track.hidden ? "Show" : "Hide")}{track.kind !== "subtitle" && toggle("muted", track.muted ? "soundOff" : "sound", track.muted ? "Unmute" : "Mute")}{toggle("locked", track.locked ? "lock" : "unlock", track.locked ? "Unlock" : "Lock")}
      <button aria-label={`Options for ${track.name}`} title="Track options" aria-haspopup="menu" onClick={onMenu}><Glyph name="more" /></button><button aria-label={`Remove ${track.name}`} title="Remove track" disabled={track.locked} onClick={onRemove}><Glyph name="close" /></button></div></div>;
}

function Playhead({ clock, scale, scroller }: { clock: Clock; scale: number; scroller: React.RefObject<HTMLDivElement | null> }) {
  const time = useTime(clock), left = time * scale;
  useEffect(() => {
    const element = scroller.current;
    if (!element || !clock.playing()) return;
    if (left > element.scrollLeft + element.clientWidth - LABEL_WIDTH - 40 || left < element.scrollLeft) element.scrollLeft = Math.max(0, left - 60);
  }, [left, clock, scroller]);
  return <div className="playhead" style={{ left: LABEL_WIDTH + left }} aria-hidden="true" />;
}
