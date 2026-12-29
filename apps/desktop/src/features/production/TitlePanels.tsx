import { useEffect, useState } from "react";
import type { Clip, FontFamily, HistoryRange, TextPreset, TextStyle } from "../../types/production";
import { Slider } from "./controls";
import { draggable } from "./dragItem";
import { historyProblem, MAX_TEXT, PRESETS } from "./titles";

export function TitlesPanel({ onAdd }: { onAdd: (preset: TextPreset) => void }) {
  return <div className="title-presets"><p className="field-hint">Added at the playhead, on a track above your pictures. You can also drag one onto a video track.</p>
    {(Object.keys(PRESETS) as TextPreset[]).map(key => <button key={key} className="preset-card" {...draggable({ type: "text", preset: key })} onClick={() => onAdd(key)}><strong style={{ fontFamily: `"${PRESETS[key].style.font}", sans-serif`, fontStyle: PRESETS[key].style.italic ? "italic" : undefined }}>{PRESETS[key].name}</strong><small>{PRESETS[key].hint}</small></button>)}
  </div>;
}

/** Everything about one title: its words, look, and place on the frame. */
export function TextFields({ clip, fonts, onChange }: { clip: Clip; fonts: FontFamily[]; onChange: (change: Partial<Clip>, merge?: boolean) => void }) {
  const style = clip.text_style!, set = (change: Partial<TextStyle>, merge = false) => onChange({ text_style: { ...style, ...change } }, merge), [text, setText] = useState(clip.text);
  useEffect(() => setText(clip.text), [clip.text, clip.uid]);
  const type = (value: string) => { setText(value); if (value.trim()) onChange({ text: value }, true); };
  const known = fonts.some(font => font.name.toLowerCase() === style.font.toLowerCase()), several = clip.text.trim().includes("\n");
  return <>
    <label className="form-field"><span>Text</span><textarea dir="auto" rows={3} maxLength={MAX_TEXT} value={text} onChange={event => type(event.target.value)} onBlur={() => { if (!text.trim()) setText(clip.text); }} /></label>
    <fieldset><legend>Text style</legend>
      <label className="form-field"><span>Preset</span><select value={style.preset} onChange={event => { const preset = event.target.value as TextPreset; onChange({ text_style: PRESETS[preset].style, label: PRESETS[preset].name }); }}>{Object.entries(PRESETS).map(([key, preset]) => <option key={key} value={key}>{preset.name}</option>)}</select></label>
      <label className="form-field"><span>Font</span><select value={known ? fonts.find(font => font.name.toLowerCase() === style.font.toLowerCase())!.name : style.font} onChange={event => set({ font: event.target.value })}>{!known && <option value={style.font}>{style.font}{fonts.length ? " (not installed)" : ""}</option>}{fonts.map(font => <option key={font.name} value={font.name}>{font.name}</option>)}</select></label>
      <div className="field-grid"><Slider label="Text size" value={style.size} min={12} max={300} step={2} onChange={size => set({ size }, true)} />
        {(several || style.history) && <Slider label={style.history ? "Year size" : "Other lines"} unit="%" value={style.detail_size} min={20} max={100} onChange={detail_size => set({ detail_size }, true)} />}
        <label className="form-field"><span>Text color</span><input type="color" value={style.color} onChange={event => set({ color: event.target.value }, true)} /></label></div>
      <div className="check-row"><label className="check-field"><input type="checkbox" checked={style.bold} onChange={event => set({ bold: event.target.checked })} /> Bold</label><label className="check-field"><input type="checkbox" checked={style.italic} onChange={event => set({ italic: event.target.checked })} /> Italic</label></div>
    </fieldset>
    {style.history ? <HistoryFields years={style.history} color={style.background_color} onYears={history => set({ history })} onColor={background_color => set({ background_color }, true)} /> : <fieldset><legend>Background</legend><div className="field-grid">
      <label className="form-field"><span>Backing</span><select value={style.background} onChange={event => set({ background: event.target.value as TextStyle["background"] })}><option value="none">None</option><option value="outline">Outline</option><option value="box">Box</option></select></label>
      {style.background !== "none" && <label className="form-field"><span>Backing color</span><input type="color" value={style.background_color} onChange={event => set({ background_color: event.target.value }, true)} /></label>}</div>
      {style.background === "box" && <Slider label="Box opacity" unit="%" value={style.background_opacity * 100} min={0} max={100} onChange={value => set({ background_opacity: value / 100 }, true)} />}</fieldset>}
    <fieldset><legend>Position</legend>
      <div className="field-grid"><label className="form-field"><span>Align</span><select value={style.align} onChange={event => set({ align: event.target.value as TextStyle["align"] })}><option value="left">Left</option><option value="center">Center</option><option value="right">Right</option></select></label>
        {!style.history && <label className="form-field"><span>Measured from</span><select value={style.anchor} onChange={event => set({ anchor: event.target.value as TextStyle["anchor"] })}><option value="top">Top edge</option><option value="middle">Middle</option><option value="bottom">Bottom edge</option></select></label>}
        <Slider label="From left" unit="%" value={style.x} min={0} max={100} onChange={x => set({ x }, true)} /><Slider label="From top" unit="%" value={style.y} min={0} max={100} onChange={y => set({ y }, true)} /></div>
      <Slider label="Widest line" unit="%" value={style.width} min={10} max={100} onChange={width => set({ width }, true)} />
    </fieldset>
  </>;
}

const YEARS: [keyof HistoryRange, string][] = [["start", "Starts"], ["end", "Ends"], ["from_year", "Highlight from"], ["to_year", "Highlight to"]];

function HistoryFields({ years, color, onYears, onColor }: { years: HistoryRange; color: string; onYears: (years: HistoryRange) => void; onColor: (color: string) => void }) {
  const [text, setText] = useState<Record<keyof HistoryRange, string>>(() => toText(years)), shown = JSON.stringify(years);
  useEffect(() => setText(toText(JSON.parse(shown))), [shown]);
  const typed = Object.fromEntries(YEARS.map(([key]) => [key, text[key].trim() ? Number(text[key]) : NaN])) as HistoryRange, problem = historyProblem(typed);
  // Several fields may have to change before the range makes sense again, so it is applied once it does.
  const apply = () => { if (!problem && JSON.stringify(typed) !== shown) onYears(typed); };
  return <fieldset><legend>Years</legend><div className="field-grid">{YEARS.map(([key, name]) => <label className="form-field" key={key}><span>{name}</span><input type="number" step={1} value={text[key]} onChange={event => setText({ ...text, [key]: event.target.value })} onBlur={apply} onKeyDown={event => { if (event.key === "Enter") apply(); }} /></label>)}</div>
    {problem ? <p className="production-note error" role="alert">{problem}</p> : <p className="field-hint">Use negative numbers for years BCE.</p>}
    <label className="form-field"><span>Highlight color</span><input type="color" value={color} onChange={event => onColor(event.target.value)} /></label></fieldset>;
}
const toText = (years: HistoryRange) => ({ start: String(years.start), end: String(years.end), from_year: String(years.from_year), to_year: String(years.to_year) });
