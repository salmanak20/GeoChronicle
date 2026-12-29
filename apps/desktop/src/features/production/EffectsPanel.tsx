import type { Clip, Effects, Look, Placement } from "../../types/production";
import { Slider } from "./controls";
import { colorMatrix, hasEffects, LOOKS, motionEffects, motionOf, MOTIONS, NEUTRAL, type Motion } from "./effects";

type Props = { clip: Clip; copied: Effects | null; onChange: (effects: Effects, merge?: boolean) => void; onCopy: (effects: Effects) => void; onApplyColor: () => void };

export function EffectsPanel({ clip, copied, onChange, onCopy, onApplyColor }: Props) {
  const { effects } = clip, set = (change: Partial<Effects>, merge = true) => onChange({ ...effects, ...change }, merge), motion = motionOf(effects);
  const place = (key: "placement" | "move_to", value: Placement, name: string) => {
    const change = (part: Partial<Placement>) => set({ [key]: { ...value, ...part } });
    return <><Slider label={`${name}Size`} unit="%" value={value.scale * 100} min={10} max={300} normal={100} onChange={scale => change({ scale: scale / 100 })} />
      <div className="field-grid"><Slider label={`${name}Horizontal`} unit="%" value={value.x} min={-100} max={100} normal={0} onChange={x => change({ x })} /><Slider label={`${name}Vertical`} unit="%" value={value.y} min={-100} max={100} normal={0} onChange={y => change({ y })} /></div></>;
  };
  return <div className="effects-panel">
    <div className="effect-actions"><button className="secondary-button" onClick={() => onCopy(effects)}>Copy</button><button className="secondary-button" disabled={!copied} onClick={() => copied && onChange({ ...copied, transition: effects.transition })}>Paste</button><button className="secondary-button" disabled={!hasEffects(effects)} onClick={() => onChange({ ...NEUTRAL, transition: effects.transition })}>Reset all</button></div>

    <fieldset><legend>Movement</legend>
      <label className="form-field"><span>Zoom or pan</span><select value={motion} onChange={event => set(motionEffects(event.target.value as Motion), false)}>{Object.entries(MOTIONS).map(([key, name]) => <option key={key} value={key}>{name}</option>)}{motion === "custom" && <option value="custom">Custom</option>}</select></label>
      {effects.move_to && <label className="form-field"><span>Speed</span><select value={effects.easing} onChange={event => set({ easing: event.target.value as Effects["easing"] }, false)}><option value="smooth">Smooth start and stop</option><option value="linear">Even</option></select></label>}
    </fieldset>

    <fieldset><legend>{effects.move_to ? "Size and position at the start" : "Size and position"}</legend>{place("placement", effects.placement, effects.move_to ? "Start: " : "")}
      {!effects.move_to && <Slider label="Opacity" unit="%" value={effects.opacity * 100} min={0} max={100} normal={100} onChange={value => set({ opacity: value / 100 })} />}</fieldset>
    {effects.move_to && <fieldset><legend>Size and position at the end</legend>{place("move_to", effects.move_to, "End: ")}<Slider label="Opacity" unit="%" value={effects.opacity * 100} min={0} max={100} normal={100} onChange={value => set({ opacity: value / 100 })} /></fieldset>}

    <fieldset><legend>Color</legend>
      <label className="form-field"><span>Look</span><select value={effects.look} onChange={event => set({ look: event.target.value as Look }, false)}>{Object.entries(LOOKS).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
      <div className="field-grid">{(["brightness", "contrast", "saturation", "temperature"] as const).map(key => <Slider key={key} label={key[0].toUpperCase() + key.slice(1)} value={effects[key]} min={-100} max={100} normal={0} onChange={value => set({ [key]: value })} />)}</div>
      {clip.kind !== "text" && <button className="secondary-button wide" onClick={onApplyColor}>{colorMatrix(effects) ? "Use these colors on every picture" : "Clear colors on every picture"}</button>}
    </fieldset>
  </div>;
}
