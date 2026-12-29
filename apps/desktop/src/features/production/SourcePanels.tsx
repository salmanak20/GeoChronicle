import { useState } from "react";
import type { Clip, Effects, MediaAsset, ProductionSources, SourceMap, SourceScene, SubtitleStyle, TimelineContent } from "../../types/production";
import type { Clock } from "./clock";
import { SecondsField } from "./controls";
import { draggable } from "./dragItem";
import { formatTime, mediaUrl } from "./productionApi";
import { clipEnd, findClip, freeStart, makeClip, moveClip, removeClip, trackFor, trimEnd, trimStart, updateClip, type AssetMap } from "./timelineModel";

export function StoryboardPanel({ projectId, sources, version, onAddScenes, onAddNarration }: { projectId: number; sources: ProductionSources; version: number; onAddScenes: (scenes: SourceScene[], narration: boolean) => void; onAddNarration: (scene: SourceScene) => void }) {
  const [narration, setNarration] = useState(true);
  const boards = sources.storyboards.filter(board => board.scenes.length);
  if (!boards.length) return <p className="field-hint">This project has no storyboard scenes yet. Create a storyboard in Content Studio, then return here.</p>;
  return <div className="material-list">{boards.map(board => {
    const hasNarration = board.scenes.some(scene => scene.narration.length);
    return <section key={board.id}><div className="material-head"><h3 dir="auto">{board.title}</h3><button className="secondary-button" onClick={() => onAddScenes(board.scenes, narration && hasNarration)}>Add all {board.scenes.length}</button></div>
      {hasNarration && <label className="check-field"><input type="checkbox" checked={narration} onChange={event => setNarration(event.target.checked)} /> Include prepared narration</label>}
      {board.scenes.map(scene => <div className="material-item" key={scene.id} {...draggable({ type: "scene", scene })}><img src={mediaUrl(projectId, "storyboard", scene.id, version)} alt="" loading="lazy" /><div><strong dir="auto">{scene.scene_number}. {scene.title}</strong><small>{formatTime(scene.duration_seconds * 1000)}{scene.geo_scenes.length ? ` · Map: ${scene.geo_scenes[0].name}` : " · Title card"}{scene.narration.length ? " · Narration" : ""}</small><div className="asset-actions"><button className="secondary-button" aria-label={`Add scene ${scene.title}`} onClick={() => onAddScenes([scene], false)}>Add scene</button>{scene.narration.length > 0 && <button className="secondary-button" aria-label={`Add narration for ${scene.title}`} onClick={() => onAddNarration(scene)}>Add narration</button>}</div></div></div>)}
    </section>;
  })}<p className="field-hint">Clips point back to these scenes. Changing the timeline never changes the storyboard.</p></div>;
}

export type SequenceOptions = { transition: Effects["transition"]; labels: boolean };

export function MapsPanel({ projectId, sources, version, onAdd, onAddSequence, onLabel }: { projectId: number; sources: ProductionSources; version: number; onAdd: (map: SourceMap) => void; onAddSequence: (maps: SourceMap[], options: SequenceOptions) => void; onLabel: (place: string) => void }) {
  const [left, setLeft] = useState<Set<number>>(new Set()), [transition, setTransition] = useState<Effects["transition"]>("crossfade"), [labels, setLabels] = useState(true);
  if (!sources.geo_scenes.length) return <p className="field-hint">This project has no map scenes yet. Create one in the Geographic Workspace, then return here.</p>;
  const chosen = sources.geo_scenes.filter(map => !left.has(map.id)), several = sources.geo_scenes.length > 1;
  const toggle = (id: number) => setLeft(current => { const next = new Set(current); if (!next.delete(id)) next.add(id); return next; });
  return <div className="material-list">{sources.geo_scenes.map(map => <div className="material-item" key={map.id} {...draggable({ type: "map", map })}><img src={mediaUrl(projectId, "geo", map.id, version)} alt="" loading="lazy" /><div><strong dir="auto">{map.name}</strong><small>{map.markers} markers · {map.routes} routes · {map.regions} regions</small>
    <div className="asset-actions"><button className="secondary-button" aria-label={`Add map ${map.name}`} onClick={() => onAdd(map)}>Add map</button>{several && <label className="check-field"><input type="checkbox" checked={!left.has(map.id)} aria-label={`Use ${map.name} in the sequence`} onChange={() => toggle(map.id)} /> In sequence</label>}</div>
    {map.places.length > 0 && <label className="form-field"><span>Label a place at the playhead</span><select value="" onChange={event => onLabel(event.target.value)}><option value="" disabled>Choose a marker</option>{map.places.map((place, index) => <option key={index} value={place}>{place}</option>)}</select></label>}</div></div>)}
    {several && <fieldset><legend>Map sequence</legend><p className="field-hint">Places maps one after another with a slow zoom, each blending into the next.</p>
      <label className="form-field"><span>Between maps</span><select value={transition} onChange={event => setTransition(event.target.value as Effects["transition"])}><option value="crossfade">Crossfade</option><option value="dissolve">Dissolve</option></select></label>
      <label className="check-field"><input type="checkbox" checked={labels} onChange={event => setLabels(event.target.checked)} /> Label each map with its name</label>
      <button className="primary-button wide" disabled={!chosen.length} onClick={() => onAddSequence(chosen, { transition, labels })}>Add {chosen.length} {chosen.length === 1 ? "map" : "maps"} as a sequence</button></fieldset>}
  </div>;
}

const PAGE = 100;

export function SubtitlePanel({ clock, content, assets, selected, onCommit, onSelect, onImport }: { clock: Clock; content: TimelineContent; assets: AssetMap; selected: string | null; onCommit: (content: TimelineContent, merge?: boolean) => void; onSelect: (uid: string | null) => void; onImport: (asset: MediaAsset) => void }) {
  const [limit, setLimit] = useState(PAGE), [problem, setProblem] = useState("");
  const style = content.subtitle_style, setStyle = (change: Partial<SubtitleStyle>, merge = false) => onCommit({ ...content, subtitle_style: { ...style, ...change } }, merge);
  const entries = content.tracks.filter(track => track.kind === "subtitle").flatMap(track => track.clips), files = [...assets.values()].filter(asset => asset.kind === "subtitle" && asset.available);
  const add = () => {
    const [next, uid] = trackFor(content, "subtitle", findClip(content, selected)?.track.uid), track = next.tracks.find(item => item.uid === uid)!, now = Math.round(clock.time());
    const blocking = track.clips.find(item => item.start_ms <= now && clipEnd(item) > now), following = track.clips.find(item => item.start_ms > now);
    const room = following ? following.start_ms - now : Infinity, length = Math.min(2500, blocking ? 2500 : room);
    const clip = makeClip({ kind: "subtitle", text: "New subtitle", duration_ms: Math.max(300, length), start_ms: 0 });
    clip.start_ms = freeStart(track, now, clip.duration_ms);
    onCommit({ ...next, tracks: next.tracks.map(item => item.uid === uid ? { ...item, clips: [...item.clips, clip].sort((a, b) => a.start_ms - b.start_ms) } : item) });
    onSelect(clip.uid);
  };
  const saveText = (clip: Clip, text: string, reset: () => void) => {
    if (!text.trim()) { setProblem("Subtitle text cannot be blank. Remove the entry instead."); reset(); return; }
    setProblem("");
    if (text !== clip.text) onCommit(updateClip(content, clip.uid, { text }));
  };
  return <div className="subtitle-panel"><button className="primary-button wide" onClick={add}>Add subtitle at playhead</button>
    {files.map(asset => <button key={asset.id} className="secondary-button wide" onClick={() => onImport(asset)}>Import entries from {asset.name}</button>)}
    {!files.length && <p className="field-hint">To use an SRT file, import it in the Media tab first.</p>}
    <fieldset><legend>Style</legend><div className="field-grid">
      <label className="form-field"><span>Size · {style.font_size}</span><input type="range" min={20} max={120} step={2} value={style.font_size} onChange={event => setStyle({ font_size: Number(event.target.value) }, true)} /></label>
      <label className="form-field"><span>Position</span><select value={style.position} onChange={event => setStyle({ position: event.target.value as SubtitleStyle["position"] })}><option value="bottom">Bottom</option><option value="middle">Middle</option><option value="top">Top</option></select></label>
      <label className="form-field"><span>Text color</span><input type="color" value={style.color} onChange={event => setStyle({ color: event.target.value }, true)} /></label>
      <label className="form-field"><span>Backing</span><select value={style.background} onChange={event => setStyle({ background: event.target.value as SubtitleStyle["background"] })}><option value="outline">Outline</option><option value="box">Solid box</option><option value="none">None</option></select></label>
      {style.background !== "none" && <label className="form-field"><span>Backing color</span><input type="color" value={style.background_color} onChange={event => setStyle({ background_color: event.target.value }, true)} /></label>}
    </div></fieldset>
    {problem && <p className="production-note error" role="alert">{problem}</p>}
    <ul className="cue-list" aria-label="Subtitle entries">{entries.slice(0, limit).map(clip => <li key={clip.uid} className={clip.uid === selected ? "selected" : ""} onFocus={() => onSelect(clip.uid)}>
      <CueText clip={clip} onSave={saveText} />
      <div className="cue-times"><SecondsField label="Start" value={clip.start_ms} onChange={value => onCommit(value < clipEnd(clip) - 100 ? trimStart(content, clip.uid, value, assets) : moveClip(content, clip.uid, value))} /><SecondsField label="End" value={clipEnd(clip)} min={clip.start_ms + 100} onChange={value => onCommit(trimEnd(content, clip.uid, value, assets))} /><button className="text-button" onClick={() => clock.seek(clip.start_ms)}>Show</button><button className="text-button" aria-label={`Remove subtitle ${clip.text}`} onClick={() => { onCommit(removeClip(content, clip.uid)); if (selected === clip.uid) onSelect(null); }}>Remove</button></div>
    </li>)}</ul>
    {entries.length > limit && <button className="secondary-button wide" onClick={() => setLimit(value => value + PAGE)}>Show {Math.min(PAGE, entries.length - limit)} more of {entries.length}</button>}
  </div>;
}

function CueText({ clip, onSave }: { clip: Clip; onSave: (clip: Clip, text: string, reset: () => void) => void }) {
  const [text, setText] = useState(clip.text), [shown, setShown] = useState(clip.text);
  if (shown !== clip.text) { setShown(clip.text); setText(clip.text); }
  return <textarea aria-label="Subtitle text" dir="auto" rows={2} maxLength={2000} value={text} onChange={event => setText(event.target.value)} onBlur={() => onSave(clip, text, () => setText(clip.text))} />;
}
