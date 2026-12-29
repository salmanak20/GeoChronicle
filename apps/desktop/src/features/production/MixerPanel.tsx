import type { TimelineContent, Track, TrackRole } from "../../types/production";
import { Slider } from "./controls";
import { addTrack, updateTrack } from "./timelineModel";

const ROLES: Record<TrackRole, string> = { standard: "Sound", narration: "Narration", music: "Music" };

/** Levels for every track that can be heard. */
export function MixerPanel({ content, onCommit }: { content: TimelineContent; onCommit: (content: TimelineContent, merge?: boolean) => void }) {
  const audio = content.tracks.filter(track => track.kind === "audio"), visual = content.tracks.filter(track => track.kind === "visual" && track.clips.some(clip => clip.kind === "asset"));
  const spoken = content.tracks.some(track => track.role === "narration" || track.clips.some(clip => clip.kind === "narration"));
  const strip = (track: Track) => {
    const set = (change: Parameters<typeof updateTrack>[2], merge = false) => onCommit(updateTrack(content, track.uid, change), merge);
    return <li key={track.uid}><div className="mixer-head"><strong dir="auto">{track.name}</strong><label className="check-field"><input type="checkbox" checked={track.muted} aria-label={`Mute ${track.name} in the mix`} onChange={event => set({ muted: event.target.checked })} /> Mute</label></div>
      <Slider label={`Volume of ${track.name}`} unit="%" value={Math.round(track.volume * 100)} min={0} max={200} step={5} normal={100} onChange={value => set({ volume: value / 100 }, true)} />
      {track.kind === "audio" && <><label className="form-field"><span>Used for</span><select aria-label={`${track.name} is used for`} value={track.role} onChange={event => { const role = event.target.value as TrackRole; set({ role, duck: role === "music" }); }}>{Object.entries(ROLES).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
        {track.role !== "narration" && <label className="check-field"><input type="checkbox" checked={track.duck} onChange={event => set({ duck: event.target.checked })} /> Lower while narration is heard</label>}</>}
    </li>;
  };
  return <div className="mixer-panel"><div className="effect-actions"><button className="secondary-button" onClick={() => onCommit(addTrack(content, "audio", { role: "music" }))}>+ Music track</button><button className="secondary-button" onClick={() => onCommit(addTrack(content, "audio", { role: "narration" }))}>+ Narration track</button></div>
    {!audio.length && <p className="field-hint">Add a track for music or narration to start mixing.</p>}
    <ul className="cue-list" aria-label="Track levels">{audio.map(strip)}{visual.map(strip)}</ul>
    {audio.some(track => track.duck) && <p className="field-hint">{spoken ? "Lowered tracks drop to a quarter of their level while narration with a recording is heard." : "There is no narration yet, so nothing is lowered."}</p>}
    <p className="field-hint">Volumes above 100% are heard in the exact preview and the finished video. Live playback stops at 100%.</p>
  </div>;
}
