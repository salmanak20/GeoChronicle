import { useEffect, useState } from "react";
import type { Clip, Issue, MediaAsset, TimelineContent } from "../../types/production";
import { formatTime } from "./productionApi";
import { clipEnd, findClip, isTouching, mediaLimit, moveClip, removeClip, trimEnd, trimStart, updateClip, type AssetMap } from "./timelineModel";

/** A seconds field that applies on Enter or when leaving it, so half-typed values are never used. */
export function SecondsField({ label, value, onChange, min = 0, max }: { label: string; value: number; onChange: (ms: number) => void; min?: number; max?: number }) {
  const shown = String(Number((value / 1000).toFixed(3)));
  const [text, setText] = useState(shown);
  useEffect(() => setText(shown), [shown]);
  const apply = () => {
    const seconds = Number(text);
    if (!text.trim() || !Number.isFinite(seconds)) { setText(shown); return; }
    const ms = Math.round(Math.max(min, Math.min(max ?? Infinity, seconds * 1000)));
    if (ms !== value) onChange(ms);
    setText(String(Number((ms / 1000).toFixed(3))));
  };
  return <label className="form-field"><span>{label}</span><input type="number" step="0.1" min={min / 1000} max={max === undefined ? undefined : max / 1000} value={text} onChange={event => setText(event.target.value)} onBlur={apply} onKeyDown={event => { if (event.key === "Enter") apply(); }} /></label>;
}

const KINDS: Record<Clip["kind"], string> = { asset: "Media", storyboard_scene: "Storyboard scene", geo_scene: "Map", narration: "Narration", subtitle: "Subtitle" };

export function Inspector({ content, assets, issues, selected, onCommit, onSelect }: { content: TimelineContent; assets: AssetMap; issues: Issue[]; selected: string | null; onCommit: (content: TimelineContent, merge?: boolean) => void; onSelect: (uid: string | null) => void }) {
  const found = findClip(content, selected);
  const [text, setText] = useState(found?.clip.text ?? "");
  useEffect(() => setText(found?.clip.text ?? ""), [found?.clip.text, found?.clip.uid]);
  if (!found) return <div className="inspector-empty"><h2>Clip settings</h2><p>Select a clip on the timeline to change its timing, transitions, and sound.</p></div>;

  const { clip, track, previous, next } = found, asset = clip.asset_id === null ? undefined : assets.get(clip.asset_id);
  const change = (fields: Partial<Clip>, merge = false) => onCommit(updateClip(content, clip.uid, fields), merge);
  const limit = mediaLimit(clip, assets), playable = limit !== Infinity, visual = track.kind === "visual";
  const audible = (clip.kind === "asset" || clip.kind === "narration") && Boolean(asset?.has_audio);
  const opening = clip.crossfade_ms ? "crossfade" : clip.fade_in_ms ? "fade" : "cut", canCrossfade = isTouching(previous, clip);
  const openingMax = Math.min(clip.duration_ms - clip.fade_out_ms, opening === "crossfade" && previous ? previous.duration_ms : Infinity), closingMax = clip.duration_ms - (clip.crossfade_ms || clip.fade_in_ms);
  const starter = (room: number) => Math.max(100, Math.min(1000, Math.floor(room / 2)));
  const choices = (kinds: MediaAsset["kind"][]) => [...assets.values()].filter(item => kinds.includes(item.kind) && (kinds[0] !== "audio" || item.has_audio));
  const attach = (id: number | null) => {
    const media = id === null ? undefined : assets.get(id);
    // Narration takes on the length of its recording, without running into the next clip.
    const length = clip.kind === "narration" && media?.duration_ms ? Math.min(media.duration_ms, (next?.start_ms ?? Infinity) - clip.start_ms) : clip.duration_ms;
    change({ asset_id: id, source_in_ms: 0, duration_ms: length });
  };
  const problems = issues.filter(issue => issue.clip_uid === clip.uid);

  return <div className="inspector"><div className="inspector-head"><div><small>{KINDS[clip.kind]} · {track.name}</small><h2 dir="auto">{clip.kind === "subtitle" ? "Subtitle" : clip.label}</h2></div><button className="danger-button" onClick={() => { onCommit(removeClip(content, clip.uid)); onSelect(null); }}>Remove</button></div>
    {problems.map(issue => <p key={issue.code} className={`production-note ${issue.severity}`}>{issue.message}</p>)}

    {clip.kind === "subtitle" && <label className="form-field"><span>Text</span><textarea dir="auto" rows={3} maxLength={2000} value={text} onChange={event => setText(event.target.value)} onBlur={() => text.trim() ? text !== clip.text && change({ text }) : setText(clip.text)} /></label>}
    {clip.kind === "narration" && <><blockquote className="narration-text" dir="auto">{clip.text}</blockquote><label className="form-field"><span>Voice recording</span><select value={clip.asset_id ?? ""} onChange={event => attach(event.target.value ? Number(event.target.value) : null)}><option value="">None (silent)</option>{choices(["audio", "video"]).map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label></>}
    {clip.kind === "storyboard_scene" && <label className="form-field"><span>Picture</span><select value={clip.asset_id ?? ""} onChange={event => attach(event.target.value ? Number(event.target.value) : null)}><option value="">Linked map or title card</option>{choices(["image", "video"]).map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>}

    <fieldset><legend>Timing (seconds)</legend><div className="field-grid">
      <SecondsField label="Start" value={clip.start_ms} onChange={value => onCommit(moveClip(content, clip.uid, value))} />
      <SecondsField label="Length" value={clip.duration_ms} min={100} onChange={value => onCommit(trimEnd(content, clip.uid, clip.start_ms + value, assets))} />
      {playable && <SecondsField label="Trim from start" value={clip.source_in_ms} max={clip.source_in_ms + clip.duration_ms - 100} onChange={value => onCommit(trimStart(content, clip.uid, clip.start_ms + value - clip.source_in_ms, assets))} />}
      {playable && <SecondsField label="Trim from end" value={Math.max(0, limit - clip.source_in_ms - clip.duration_ms)} max={limit - clip.source_in_ms - 100} onChange={value => onCommit(trimEnd(content, clip.uid, clip.start_ms + limit - clip.source_in_ms - value, assets))} />}
    </div><p className="field-hint">Ends at {formatTime(clipEnd(clip), true)}{playable && ` · source is ${formatTime(limit, true)}`}</p></fieldset>

    {visual && <fieldset><legend>Transitions</legend><div className="field-grid">
      <label className="form-field"><span>Start with</span><select value={opening} onChange={event => { const kind = event.target.value, length = starter(Math.min(clip.duration_ms - clip.fade_out_ms, kind === "crossfade" && previous ? previous.duration_ms : Infinity)); change({ crossfade_ms: kind === "crossfade" ? length : 0, fade_in_ms: kind === "fade" ? length : 0 }); }}><option value="cut">Cut</option><option value="fade">Fade in</option><option value="crossfade" disabled={!canCrossfade && opening !== "crossfade"}>Crossfade</option></select></label>
      {opening !== "cut" && <SecondsField label="Lasts" value={clip.crossfade_ms || clip.fade_in_ms} min={50} max={openingMax} onChange={value => change(opening === "crossfade" ? { crossfade_ms: value } : { fade_in_ms: value })} />}
      <label className="form-field"><span>End with</span><select value={clip.fade_out_ms ? "fade" : "cut"} onChange={event => change({ fade_out_ms: event.target.value === "fade" ? starter(closingMax) : 0 })}><option value="cut">Cut</option><option value="fade">Fade out</option></select></label>
      {clip.fade_out_ms > 0 && <SecondsField label="Lasts" value={clip.fade_out_ms} min={50} max={closingMax} onChange={value => change({ fade_out_ms: value })} />}
    </div>{!canCrossfade && <p className="field-hint">To crossfade, place this clip directly after another one.</p>}
      <label className="form-field"><span>Picture size</span><select value={clip.fit} onChange={event => change({ fit: event.target.value as Clip["fit"] })}><option value="contain">Show whole picture</option><option value="cover">Fill the frame</option></select></label></fieldset>}

    {audible && <fieldset><legend>Sound</legend>
      <label className="form-field"><span>Volume · {Math.round(clip.volume * 100)}%</span><input type="range" min={0} max={200} step={5} value={Math.round(clip.volume * 100)} onChange={event => change({ volume: Number(event.target.value) / 100 }, true)} /></label>
      <label className="check-field"><input type="checkbox" checked={clip.muted} onChange={event => change({ muted: event.target.checked })} /> Mute this clip</label>
      {!visual && <div className="field-grid"><SecondsField label="Fade in" value={clip.fade_in_ms} max={clip.duration_ms - clip.fade_out_ms} onChange={value => change({ fade_in_ms: value })} /><SecondsField label="Fade out" value={clip.fade_out_ms} max={clip.duration_ms - clip.fade_in_ms} onChange={value => change({ fade_out_ms: value })} /></div>}
      {clip.volume > 1 && <p className="field-hint">Live playback stops at 100%. The export uses the full volume.</p>}
    </fieldset>}
  </div>;
}
