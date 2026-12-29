import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import type { Clip, Issue, TimelineContent, Track, TrackKind } from "../../types/production";
import { useTime, type Clock } from "./clock";
import { formatTime, mediaUrl } from "./productionApi";
import { addTrack, clipEnd, contentDuration, findClip, isTouching, moveClip, removeClip, removeTrack, snap, trimEnd, trimStart, updateTrack, type AssetMap } from "./timelineModel";

const STEPS = [100, 250, 500, 1000, 2000, 5000, 10_000, 15_000, 30_000, 60_000, 120_000, 300_000, 600_000, 1_800_000];
const MIN_SCALE = 0.0001, MAX_SCALE = 0.4; // Pixels per millisecond.
const LABEL_WIDTH = 148, SNAP_PX = 8;
type Drag = { uid: string; mode: "move" | "start" | "end"; originX: number; original: TimelineContent; clip: Clip; moved: boolean };

export function TimelineView({ clock, content, assets, issues, projectId, version, selected, onSelect, onDraft, onCommit }: {
  clock: Clock; content: TimelineContent; assets: AssetMap; issues: Issue[]; projectId: number; version: number; selected: string | null;
  onSelect: (uid: string | null) => void; onDraft: (content: TimelineContent | null) => void; onCommit: (content: TimelineContent) => void;
}) {
  const scroller = useRef<HTMLDivElement>(null), drag = useRef<Drag | null>(null), draft = useRef<TimelineContent | null>(null);
  const [scale, setScale] = useState(0.05), [view, setView] = useState({ left: 0, width: 1200 });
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

  const zoom = (next: number) => {
    const element = scroller.current, bounded = Math.max(MIN_SCALE, Math.min(MAX_SCALE, next)), anchor = clock.time();
    if (element) { const offset = anchor * scale - element.scrollLeft; requestAnimationFrame(() => { element.scrollLeft = Math.max(0, anchor * bounded - offset); }); }
    setScale(bounded);
  };
  const fit = () => { setScale(Math.max(MIN_SCALE, Math.min(MAX_SCALE, (view.width - LABEL_WIDTH - 30) / Math.max(1000, duration)))); if (scroller.current) scroller.current.scrollLeft = 0; };

  const timeAt = (clientX: number) => {
    const element = scroller.current!;
    return Math.max(0, (clientX - element.getBoundingClientRect().left - LABEL_WIDTH + element.scrollLeft) / scale);
  };
  const scrub = (event: PointerEvent<HTMLElement>) => {
    if (event.type === "pointerdown") event.currentTarget.setPointerCapture?.(event.pointerId);
    if (event.buttons & 1) clock.seek(snap(content, timeAt(event.clientX), SNAP_PX / scale));
  };

  const begin = (event: PointerEvent, clip: Clip, mode: Drag["mode"]) => {
    if (event.button !== 0) return;
    event.stopPropagation();
    (event.currentTarget as HTMLElement).setPointerCapture?.(event.pointerId);
    drag.current = { uid: clip.uid, mode, originX: event.clientX, original: content, clip, moved: false };
    onSelect(clip.uid);
  };
  const during = (event: PointerEvent) => {
    const state = drag.current;
    if (!state || (!state.moved && Math.abs(event.clientX - state.originX) < 3 && state.mode !== "move")) return;
    const delta = (event.clientX - state.originX) / scale, tolerance = SNAP_PX / scale, marks = [clock.time()];
    const trackUid = state.mode === "move" ? document.elementsFromPoint?.(event.clientX, event.clientY).map(item => (item as HTMLElement).dataset.track).find(Boolean) : undefined;
    if (!state.moved && Math.abs(event.clientX - state.originX) < 3 && (!trackUid || state.original.tracks.some(track => track.uid === trackUid && track.clips.some(item => item.uid === state.uid)))) return;
    state.moved = true;
    if (state.mode === "move") {
      const wanted = state.clip.start_ms + delta, start = snap(state.original, wanted, tolerance, marks, state.uid), end = snap(state.original, wanted + state.clip.duration_ms, tolerance, marks, state.uid) - state.clip.duration_ms;
      draft.current = moveClip(state.original, state.uid, start !== wanted ? start : end, trackUid);
    } else {
      const edge = state.mode === "start" ? state.clip.start_ms : clipEnd(state.clip), wanted = snap(state.original, edge + delta, tolerance, marks, state.uid);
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
    if (event.key === "Delete" || event.key === "Backspace") { event.preventDefault(); onCommit(removeClip(content, clip.uid)); onSelect(null); }
  };

  const step = STEPS.find(value => value * scale >= 64) ?? STEPS[STEPS.length - 1];
  const from = Math.max(0, view.left / scale - step), until = (view.left + view.width) / scale + step;
  const ticks: number[] = [];
  for (let time = Math.floor(from / step) * step; time <= Math.min(until, width / scale); time += step) ticks.push(time);

  return <section className="timeline" aria-label="Production timeline">
    <div className="timeline-toolbar">
      <div className="timeline-add"><span>Add track</span>{(["visual", "audio", "subtitle"] as TrackKind[]).map(kind => <button key={kind} className="secondary-button" onClick={() => onCommit(addTrack(content, kind))}>+ {{ visual: "Video", audio: "Audio", subtitle: "Subtitles" }[kind]}</button>)}</div>
      <div className="timeline-zoom"><button className="secondary-button" onClick={() => zoom(scale / 1.5)} aria-label="Zoom out">−</button><input type="range" aria-label="Timeline zoom" min={Math.log(MIN_SCALE)} max={Math.log(MAX_SCALE)} step={0.05} value={Math.log(scale)} onChange={event => zoom(Math.exp(Number(event.target.value)))} /><button className="secondary-button" onClick={() => zoom(scale * 1.5)} aria-label="Zoom in">+</button><button className="secondary-button" onClick={fit}>Fit</button></div>
    </div>
    <div className="timeline-scroll" ref={scroller} onScroll={event => setView({ left: event.currentTarget.scrollLeft, width: event.currentTarget.clientWidth || 1200 })}>
      <div className="timeline-body" style={{ width: width + LABEL_WIDTH }}>
        <div className="timeline-row ruler-row"><div className="track-label">Time</div>
          <div className="ruler" data-testid="ruler" onPointerDown={scrub} onPointerMove={scrub}>{ticks.map(time => <span key={time} style={{ left: time * scale }}>{formatTime(time, step < 1000)}</span>)}</div>
        </div>
        {rows.map(track => <div className={`timeline-row ${track.kind}${track.hidden ? " hidden-track" : ""}`} key={track.uid}>
          <TrackLabel track={track} content={content} onCommit={onCommit} />
          <div className="lane" data-track={track.uid} role="list" aria-label={`${track.name} track`} onPointerDown={event => { if (event.target === event.currentTarget) { onSelect(null); scrub(event); } }}>
            {track.clips.map((clip, index) => {
              if (clipEnd(clip) < from || clip.start_ms > until) return null;
              const asset = clip.asset_id === null ? null : assets.get(clip.asset_id), issue = problemClips.get(clip.uid), size = Math.max(4, clip.duration_ms * scale);
              const art = asset?.has_thumbnail ? mediaUrl(projectId, "thumbnail", asset.id) : clip.kind === "geo_scene" && clip.geo_scene_id ? mediaUrl(projectId, "geo", clip.geo_scene_id, version) : clip.kind === "storyboard_scene" && clip.storyboard_scene_id && !asset ? mediaUrl(projectId, "storyboard", clip.storyboard_scene_id, version) : null;
              const name = clip.kind === "subtitle" ? clip.text : clip.label;
              return <div key={clip.uid} role="listitem" tabIndex={0} aria-label={`${name}, ${formatTime(clip.start_ms, true)} to ${formatTime(clipEnd(clip), true)}`} aria-current={selected === clip.uid ? "true" : undefined} title={issue?.message ?? name}
                className={`clip kind-${clip.kind}${selected === clip.uid ? " selected" : ""}${issue ? ` has-${issue.severity}` : ""}${clip.muted ? " muted" : ""}`} style={{ left: clip.start_ms * scale, width: size }}
                onPointerDown={event => begin(event, clip, "move")} onPointerMove={during} onPointerUp={() => finish(false)} onPointerCancel={() => finish(true)} onKeyDown={event => onKey(event, clip)} onFocus={() => onSelect(clip.uid)}>
                {art && size > 46 && <img src={art} alt="" draggable={false} />}
                {clip.crossfade_ms > 0 && <i className={`fade-mark cross${isTouching(track.clips[index - 1], clip) ? "" : " broken"}`} style={{ width: clip.crossfade_ms * scale }} title="Crossfade" />}
                {clip.fade_in_ms > 0 && <i className="fade-mark in" style={{ width: clip.fade_in_ms * scale }} title="Fade in" />}
                {clip.fade_out_ms > 0 && <i className="fade-mark out" style={{ width: clip.fade_out_ms * scale }} title="Fade out" />}
                {size > 24 && <span dir="auto">{name}</span>}
                <b className="handle left" data-testid={`trim-start-${clip.uid}`} onPointerDown={event => begin(event, clip, "start")} /><b className="handle right" data-testid={`trim-end-${clip.uid}`} onPointerDown={event => begin(event, clip, "end")} />
              </div>;
            })}
          </div>
        </div>)}
        <Playhead clock={clock} scale={scale} scroller={scroller} />
      </div>
    </div>
    <p className="timeline-help">Drag clips to move them and their edges to trim. Selected clip: arrow keys move, Alt + arrows change length, Delete removes.</p>
  </section>;
}

function TrackLabel({ track, content, onCommit }: { track: Track; content: TimelineContent; onCommit: (content: TimelineContent) => void }) {
  const [name, setName] = useState(track.name);
  useEffect(() => setName(track.name), [track.name]);
  const save = () => { const next = name.trim().slice(0, 120); if (!next) setName(track.name); else if (next !== track.name) onCommit(updateTrack(content, track.uid, { name: next })); };
  const remove = () => { if (!track.clips.length || window.confirm(`Remove “${track.name}” and its ${track.clips.length} ${track.clips.length === 1 ? "clip" : "clips"}?`)) onCommit(removeTrack(content, track.uid)); };
  return <div className="track-label"><input aria-label={`Name of ${track.name}`} value={name} maxLength={120} onChange={event => setName(event.target.value)} onBlur={save} onKeyDown={event => { if (event.key === "Enter") event.currentTarget.blur(); }} />
    <div>{track.kind !== "audio" && <button aria-pressed={track.hidden} aria-label={`${track.hidden ? "Show" : "Hide"} ${track.name}`} onClick={() => onCommit(updateTrack(content, track.uid, { hidden: !track.hidden }))}>{track.hidden ? "Show" : "Hide"}</button>}
      {track.kind !== "subtitle" && <button aria-pressed={track.muted} aria-label={`${track.muted ? "Unmute" : "Mute"} ${track.name}`} onClick={() => onCommit(updateTrack(content, track.uid, { muted: !track.muted }))}>{track.muted ? "Unmute" : "Mute"}</button>}
      <button aria-label={`Remove ${track.name}`} title="Remove track" onClick={remove}>✕</button></div></div>;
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
