import { useEffect, useMemo, useRef, useState } from "react";
import type { CameraKeyframe, CameraPresets, Easing, MapPicture, PresetNeed, Scene } from "../../types/geo";
import type { MediaAsset } from "../../types/production";
import { SecondsField, Slider } from "../production/controls";
import { errorText, formatTime, productionApi } from "../production/productionApi";
import { addKeyframe, cameraDuration, changeKeyframe, keyframeProblem, MAX_CAMERA_MS, removeKeyframe, stretch } from "./camera";
import { geoApi } from "./geoApi";
import { MapCanvas } from "./MapCanvas";

export type MapView = { lat: number; lon: number; zoom: number };
const SHAPES: Record<string, string> = { "16:9": "16 / 9", "9:16": "9 / 16", "1:1": "1 / 1", "4:3": "4 / 3" };
const EASINGS: [Easing, string][] = [["smooth", "Smooth"], ["linear", "Steady"], ["ease_in", "Speed up"], ["ease_out", "Slow down"]];
const NEEDS: Record<PresetNeed, string> = { country: "a country", content: "something drawn on this map", marker: "a marker", two_regions: "two regions", route: "a route", two_markers: "two markers" };
const MAX_PICTURES = 8, MAX_KEYFRAMES = 50;
const round = (value: number, digits: number) => Number(value.toFixed(digits));

const missing = (need: PresetNeed | null, scene: Scene) => {
  const has = { country: true, content: scene.markers.length + scene.routes.length + scene.regions.length > 0, marker: scene.markers.length > 0, two_regions: scene.regions.length > 1, route: scene.routes.length > 0, two_markers: scene.markers.length > 1 };
  return need !== null && !has[need];
};

/** Keyframes, presets, live preview, and pinned pictures of one map scene. */
export function CameraEditor({ projectId, scene, aspectRatio, mapView, onShowView, onSaved }: { projectId: number; scene: Scene; aspectRatio: string; mapView: () => MapView; onShowView: (view: MapView) => void; onSaved: (scene: Scene) => void }) {
  const [frames, setFrames] = useState<CameraKeyframe[]>(scene.camera?.keyframes ?? []), [pictures, setPictures] = useState<MapPicture[]>(scene.overlays ?? []);
  const [ms, setMs] = useState(0), [playing, setPlaying] = useState(false), [presets, setPresets] = useState<CameraPresets | null>(null), [images, setImages] = useState<MediaAsset[]>([]);
  const [preset, setPreset] = useState("country_focus"), [seconds, setSeconds] = useState(7000), [country, setCountry] = useState(""), [target, setTarget] = useState(""), [saved, setSaved] = useState(""), [recentre, setRecentre] = useState(true), [name, setName] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [message, setMessage] = useState("");
  const duration = cameraDuration({ keyframes: frames }), problem = keyframeProblem(frames), current = presets?.built_in.find(item => item.id === preset);
  const changed = JSON.stringify([frames, pictures]) !== JSON.stringify([scene.camera?.keyframes ?? [], scene.overlays ?? []]);
  const draft = useMemo<Scene>(() => ({ ...scene, camera: frames.length ? { keyframes: frames } : null, overlays: pictures }), [scene, frames, pictures]);

  // Another scene, or a newly saved version of this one, replaces the draft.
  const source = JSON.stringify([scene.id, scene.camera ?? null, scene.overlays ?? []]);
  useEffect(() => { setFrames(scene.camera?.keyframes ?? []); setPictures(scene.overlays ?? []); setPlaying(false); }, [source]);
  useEffect(() => { setMs(0); setError(""); setMessage(""); setTarget(""); }, [scene.id]);
  const loadPresets = () => geoApi.presets().then(rows => { if (rows?.built_in) setPresets(rows); });
  useEffect(() => {
    loadPresets().catch(reason => setError(errorText(reason)));
    productionApi.assets(projectId).then(rows => setImages((rows ?? []).filter(row => row.kind === "image" && row.available))).catch(() => { /* Pictures can be added once media is available. */ });
  }, [projectId]);

  const started = useRef(0);
  useEffect(() => {
    if (!playing) return;
    let handle = 0;
    const tick = (now: number) => { const at = now - started.current; if (at >= duration) { setMs(duration); setPlaying(false); } else { setMs(at); handle = requestAnimationFrame(tick); } };
    handle = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(handle);
  }, [playing, duration]);
  const play = () => { const from = ms >= duration ? 0 : ms; started.current = performance.now() - from; setMs(from); setPlaying(true); };

  const attempt = async (task: () => Promise<unknown>, done: string) => { setBusy(true); setError(""); setMessage(""); try { await task(); setMessage(done); } catch (reason) { setError(errorText(reason)); } finally { setBusy(false); } };
  const view = () => { const at = mapView(); return { lat: round(Math.max(-85, Math.min(85, at.lat)), 5), lon: round(((at.lon + 180) % 360 + 360) % 360 - 180, 5), zoom: round(Math.min(18, at.zoom), 3) }; };
  const edit = (next: CameraKeyframe[]) => { setPlaying(false); setMessage(""); setFrames(next); };
  const show = (index: number) => { setPlaying(false); setMs(frames[index].time_ms); onShowView(frames[index]); };
  const applyPreset = () => attempt(async () => {
    if (frames.length && !window.confirm("Replace the current keyframes with this preset?")) return;
    const picked = target ? Number(target) : undefined;
    const camera = await geoApi.build(projectId, scene.id, { preset, duration_ms: seconds, ...(current?.needs === "country" ? { country } : {}), ...(current?.needs === "marker" && picked ? { marker_id: picked } : {}), ...(current?.needs === "route" && picked ? { route_id: picked } : {}) });
    setFrames(camera.keyframes); setMs(0);
  }, "Preset applied. Play it, adjust the keyframes if you like, then save.");
  const applySaved = () => attempt(async () => { const camera = await geoApi.buildSaved(projectId, scene.id, Number(saved), recentre); setFrames(camera.keyframes); setMs(0); }, "Saved camera applied. Save to keep it on this map.");
  const save = () => attempt(async () => { onSaved(await geoApi.save(projectId, scene.id, { camera: frames.length ? { keyframes: frames } : null, overlays: pictures })); }, frames.length > 1 ? "Camera saved. It will move in the preview and in the exported video." : "Saved.");
  const savePreset = () => attempt(async () => { await geoApi.savePreset(name.trim(), { keyframes: frames }); setName(""); await loadPresets(); }, "Camera preset saved. You can use it on any map.");
  const removeSaved = () => { const row = presets?.saved.find(item => item.id === Number(saved)); if (row && window.confirm(`Delete the camera preset “${row.name}”? Maps that already use it keep their camera.`)) void attempt(async () => { await geoApi.deletePreset(row.id); setSaved(""); await loadPresets(); }, "Camera preset deleted."); };
  const setPicture = (index: number, change: Partial<MapPicture>) => { setMessage(""); setPictures(rows => rows.map((row, at) => at === index ? { ...row, ...change } : row)); };
  const addPicture = (id: string) => { const at = view(); setPictures(rows => [...rows, { uid: `pin-${crypto.randomUUID().slice(0, 13)}`, asset_id: Number(id), lat: at.lat, lon: at.lon, width: 18, opacity: 1, visible: true }]); };
  const choices = current?.needs === "marker" ? scene.markers.map(row => ({ id: row.id, name: row.label })) : current?.needs === "route" ? scene.routes.map(row => ({ id: row.id, name: row.name })) : [];
  const unavailable = !current || missing(current.needs, scene) || (current.needs === "country" && !presets?.countries.includes(country));

  return <section className="camera-editor" aria-label="Camera movement"><div className="section-heading"><div><h2>Camera movement</h2><p>Positions the map moves through. The exported video follows exactly the movement shown here.</p></div><div className="camera-save">{changed && <span className="save-state dirty" role="status">Unsaved changes</span>}<button className="secondary-button" disabled={busy || !changed} onClick={() => { setFrames(scene.camera?.keyframes ?? []); setPictures(scene.overlays ?? []); }}>Discard</button><button className="primary-button" disabled={busy || !changed || problem !== null} onClick={() => void save()}>Save camera</button></div></div>
    {error && <p className="geo-notice error" role="alert">{error}</p>}{message && <p className="geo-notice" role="status">{message}</p>}{problem && <p className="geo-notice error" role="alert">{problem}</p>}
    <div className="camera-grid">
      <div className="camera-preview"><div className="camera-frame"><MapCanvas scene={draft} ms={ms} projectId={projectId} style={{ aspectRatio: SHAPES[aspectRatio] ?? SHAPES["16:9"] }} label="Camera preview" /></div>
        <div className="camera-transport"><button className="secondary-button" disabled={!duration} onClick={() => playing ? setPlaying(false) : play()}>{playing ? "Pause" : "Play"}</button><input type="range" aria-label="Camera time" min={0} max={duration || 1} step={10} value={Math.min(ms, duration)} disabled={!duration} onChange={event => { setPlaying(false); setMs(Number(event.target.value)); }} /><output>{formatTime(ms, true)} / {formatTime(duration, true)}</output></div>
      </div>
      <div className="camera-tools">
        <fieldset><legend>Start from a preset</legend>
          <label className="form-field"><span>Movement</span><select value={preset} onChange={event => { const next = presets?.built_in.find(item => item.id === event.target.value); setPreset(event.target.value); setTarget(""); if (next) setSeconds(next.duration_ms); }}>{presets?.built_in.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
          {current && <p className="field-hint">{current.description}{missing(current.needs, scene) && <strong> This map needs {NEEDS[current.needs!]} first.</strong>}</p>}
          <div className="field-grid">
            {current?.needs === "country" && <label className="form-field"><span>Country</span><input list="camera-countries" value={country} placeholder="Type a name" onChange={event => setCountry(event.target.value)} /><datalist id="camera-countries">{presets?.countries.map(item => <option key={item} value={item} />)}</datalist></label>}
            {choices.length > 1 && <label className="form-field"><span>{current?.needs === "marker" ? "Marker" : "Route"}</span><select value={target} onChange={event => setTarget(event.target.value)}><option value="">First one</option>{choices.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>}
            <SecondsField label="Lasts (seconds)" value={seconds} min={1000} max={MAX_CAMERA_MS} onChange={setSeconds} />
          </div>
          <button className="secondary-button wide" disabled={busy || unavailable} onClick={() => void applyPreset()}>Apply preset</button>
        </fieldset>
        <fieldset><legend>Your camera presets</legend>
          {presets?.saved.length ? <><label className="form-field"><span>Saved camera</span><select value={saved} onChange={event => setSaved(event.target.value)}><option value="">Choose…</option>{presets.saved.map(item => <option key={item.id} value={item.id}>{item.name} · {formatTime(item.duration_ms, true)}</option>)}</select></label>
            <label className="check-field"><input type="checkbox" checked={recentre} onChange={event => setRecentre(event.target.checked)} /> Move it to this map’s center</label><div className="asset-actions"><button className="secondary-button" disabled={!saved || busy} onClick={() => void applySaved()}>Apply</button><button className="text-button" disabled={!saved || busy} onClick={removeSaved}>Delete</button></div></> : <p className="field-hint">Save a movement here to use it on other maps.</p>}
          {frames.length > 1 && <form className="inline-form" onSubmit={event => { event.preventDefault(); void savePreset(); }}><input aria-label="Camera preset name" placeholder="Name this movement" maxLength={120} value={name} onChange={event => setName(event.target.value)} /><button className="secondary-button" disabled={!name.trim() || busy || problem !== null}>Save preset</button></form>}
        </fieldset>
      </div>
    </div>

    <div className="material-head"><h3>Keyframes</h3><div className="asset-actions">{duration > 0 && <SecondsField label="Whole move (seconds)" value={duration} min={Math.max(1000, (frames.length - 1) * 200)} max={MAX_CAMERA_MS} onChange={value => edit(stretch(frames, value))} />}<button className="secondary-button" disabled={frames.length >= MAX_KEYFRAMES} onClick={() => { const next = addKeyframe(frames, { ...view(), bearing: frames[frames.length - 1]?.bearing ?? 0 }); edit(next); setMs(next[next.length - 1].time_ms); }}>Add current map view</button></div></div>
    {!frames.length ? <p className="field-hint">No movement: the map stays still. Move the map above to where the camera should start and choose “Add current map view”, then add where it should go next.</p>
      : <div className="table-scroll"><table className="keyframes"><thead><tr><th scope="col">#</th><th scope="col">Time (s)</th><th scope="col">Latitude</th><th scope="col">Longitude</th><th scope="col">Zoom</th><th scope="col">Rotation (°)</th><th scope="col">Travel</th><th scope="col">Pace</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead><tbody>{frames.map((frame, index) => <tr key={index} className={ms === frame.time_ms ? "current" : ""}>
        <td>{index + 1}</td><td>{index ? <NumberCell label={`Time of keyframe ${index + 1}`} value={frame.time_ms / 1000} step={0.1} onChange={value => edit(changeKeyframe(frames, index, { time_ms: Math.max(0, Math.round(value * 1000)) }))} /> : "0"}</td>
        {([["lat", "Latitude", 0.5], ["lon", "Longitude", 0.5], ["zoom", "Zoom", 0.1], ["bearing", "Rotation", 5]] as const).map(([field, label, step]) => <td key={field}><NumberCell label={`${label} of keyframe ${index + 1}`} value={frame[field]} step={step} onChange={value => edit(changeKeyframe(frames, index, { [field]: value }))} /></td>)}
        <td>{index > 0 && <select aria-label={`Travel to keyframe ${index + 1}`} value={frame.path} onChange={event => edit(changeKeyframe(frames, index, { path: event.target.value as CameraKeyframe["path"] }))}><option value="direct">Glide</option><option value="fly">Fly over</option></select>}</td>
        <td>{index > 0 && <select aria-label={`Pace to keyframe ${index + 1}`} value={frame.easing} onChange={event => edit(changeKeyframe(frames, index, { easing: event.target.value as Easing }))}>{EASINGS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>}</td>
        <td className="keyframe-actions"><button className="text-button" onClick={() => show(index)} aria-label={`Show keyframe ${index + 1} on the map`}>Show</button><button className="text-button" onClick={() => edit(changeKeyframe(frames, index, view()))} aria-label={`Set keyframe ${index + 1} to the current map view`}>Use map view</button><button className="text-button" onClick={() => edit(removeKeyframe(frames, index))} aria-label={`Remove keyframe ${index + 1}`}>Remove</button></td>
      </tr>)}</tbody></table></div>}

    <div className="material-head"><h3>Pictures on the map</h3><label className="form-field"><span className="sr-only">Add a picture</span><select aria-label="Add a picture to the map" value="" disabled={!images.length || pictures.length >= MAX_PICTURES} onChange={event => addPicture(event.target.value)}><option value="">{images.length ? "Add a picture at the map’s center…" : "Import or generate pictures first"}</option>{images.map(image => <option key={image.id} value={image.id}>{image.name}</option>)}</select></label></div>
    {pictures.map((picture, index) => { const title = images.find(image => image.id === picture.asset_id)?.name ?? "Missing picture"; return <div className="map-picture" key={picture.uid}><strong title={title}>{title}</strong><Slider label="Width" unit="%" min={5} max={80} value={picture.width} onChange={width => setPicture(index, { width })} /><Slider label="Opacity" unit="%" min={10} max={100} step={5} value={picture.opacity * 100} onChange={value => setPicture(index, { opacity: value / 100 })} /><label className="check-field"><input type="checkbox" checked={picture.visible} onChange={event => setPicture(index, { visible: event.target.checked })} /> Show</label><button className="text-button" onClick={() => { const at = view(); setPicture(index, { lat: at.lat, lon: at.lon }); }}>Move to map center</button><button className="text-button" aria-label={`Remove ${title} from the map`} onClick={() => { setMessage(""); setPictures(rows => rows.filter(row => row.uid !== picture.uid)); }}>Remove</button></div>; })}
  </section>;
}

/** Applies on Enter or when leaving the field, so half-typed numbers never move the camera. */
function NumberCell({ label, value, step, onChange }: { label: string; value: number; step: number; onChange: (value: number) => void }) {
  const shown = String(round(value, 3)), [text, setText] = useState(shown);
  useEffect(() => setText(shown), [shown]);
  const apply = () => { const next = Number(text); if (!text.trim() || !Number.isFinite(next)) setText(shown); else if (next !== Number(shown)) onChange(next); };
  return <input type="number" aria-label={label} step={step} value={text} onChange={event => setText(event.target.value)} onBlur={apply} onKeyDown={event => { if (event.key === "Enter") apply(); }} />;
}
