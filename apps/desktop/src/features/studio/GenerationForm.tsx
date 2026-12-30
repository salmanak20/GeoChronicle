import { useEffect, useState, type FormEvent } from "react";
import type { MediaAsset, ProductionSources } from "../../types/production";
import type { AiModel, AiOverview, GenerationInput, GenerationKind, GenerationRequest, Voice, VoiceSettings } from "../../types/studio";
import { Slider } from "../production/controls";
import { errorText } from "../production/productionApi";
import { choiceKey, modelOptions, STATUS_TEXT, studioApi } from "./studioApi";

const NOUN = { image: "picture", video: "video", speech: "narration" };
const PLACEHOLDER = { image: "A caravan crossing the Taklamakan desert at dawn, wide shot, muted colors", video: "Slow aerial shot over a walled desert city at sunset", speech: "Write or paste the narration" };
const NEUTRAL_VOICE: VoiceSettings = { stability: 0.5, similarity_boost: 0.75, style: 0 };
const pick = <T,>(values: T[], wanted: T | null | undefined, preferred?: T): T | null => values.includes(wanted as T) ? wanted as T : values.includes(preferred as T) ? preferred as T : values[0] ?? null;

type Fields = Required<Pick<GenerationInput, "prompt" | "count" | "audio" | "speed">> & { negative: string; aspect: string | null; resolution: string | null; quality: string | null; duration: number | null; voice: string; language: string; style: string; voiceSettings: VoiceSettings | null; image: number | null; segment: number | null };
const EMPTY: Fields = { prompt: "", count: 1, audio: false, speed: 1, negative: "", aspect: null, resolution: null, quality: null, duration: null, voice: "", language: "", style: "", voiceSettings: null, image: null, segment: null };

const fieldsOf = (input: GenerationInput): Fields => ({ prompt: input.prompt, count: input.count ?? 1, audio: input.audio ?? false, speed: input.speed ?? 1, negative: input.negative_prompt ?? "", aspect: input.aspect ?? null, resolution: input.resolution ?? null, quality: input.quality ?? null, duration: input.duration ?? null, voice: input.voice ?? "", language: input.language ?? "", style: input.style ?? "", voiceSettings: input.voice_settings ?? null, image: input.image_asset_id ?? null, segment: input.narration_segment_id ?? null });

/** Asks only for what the chosen model accepts. */
export function GenerationForm({ kind, overview, images, sources, aspectRatio, language, preset, onGenerate, onOpenSettings }: { kind: GenerationKind; overview: AiOverview; images: MediaAsset[]; sources: ProductionSources | null; aspectRatio: string; language: string; preset: GenerationRequest | null; onGenerate: (request: GenerationRequest) => Promise<void>; onOpenSettings: () => void }) {
  const options = modelOptions(overview, kind), usual = overview.defaults[kind];
  const first = options.find(option => usual && option.key === choiceKey(usual) && option.provider.status === "ready") ?? options[0];
  const [key, setKey] = useState(preset ? choiceKey(preset) : first?.key ?? ""), [fields, setFields] = useState<Fields>(preset ? fieldsOf(preset) : { ...EMPTY, language: "" });
  const [voices, setVoices] = useState<Voice[] | null>(null), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const chosen = options.find(option => option.key === key) ?? first, model: AiModel | undefined = chosen?.model, ready = chosen?.provider.status === "ready";
  const set = (change: Partial<Fields>) => setFields(current => ({ ...current, ...change }));

  const loadVoices = () => { if (!chosen || kind !== "speech" || !ready) return; setVoices(null); setError(""); studioApi.voices(chosen.provider.id).then(rows => setVoices(rows ?? [])).catch(reason => { setVoices([]); setError(errorText(reason)); }); };
  useEffect(loadVoices, [chosen?.provider.id, kind, ready]);

  if (!model || !chosen) return <p className="field-hint">No model is available for this.</p>;
  const withPicture = model.image_input && fields.image !== null, aspects = withPicture && model.image_aspects.length ? model.image_aspects : model.aspects;
  const aspect = pick(aspects, fields.aspect, aspectRatio), resolution = pick(model.resolutions, fields.resolution), quality = pick(model.qualities, fields.quality, "auto"), duration = pick(model.durations, fields.duration, 8);
  const voice = voices?.find(item => item.id === fields.voice) ?? voices?.[0], speed = model.speed ? Math.min(model.speed[1], Math.max(model.speed[0], fields.speed)) : 1;
  const segments = kind === "speech" ? sources?.storyboards.flatMap(board => board.scenes.flatMap(scene => scene.narration.map(item => ({ ...item, title: `${scene.scene_number}. ${scene.title}` })))) ?? [] : [];
  const tooLong = fields.prompt.length > model.max_prompt, languageValid = !fields.language || /^[a-z]{2,3}$/.test(fields.language);

  const submit = async (event: FormEvent) => {
    event.preventDefault(); setError("");
    if (!fields.prompt.trim()) { setError(kind === "speech" ? "Write the text to speak." : `Describe the ${NOUN[kind]} first.`); return; }
    if (model.language && !languageValid) { setError("Use a language code such as en or ur."); return; }
    setBusy(true);
    try {
      await onGenerate({
        kind, provider: chosen.provider.id, model: model.id, prompt: fields.prompt.trim(),
        ...(kind === "speech" ? {
          voice: voice?.id ?? null, voice_name: voice?.name ?? null, narration_segment_id: segments.some(item => item.id === fields.segment) ? fields.segment : null, speed,
          ...(model.style && fields.style.trim() ? { style: fields.style.trim() } : {}), ...(model.language && fields.language ? { language: fields.language } : {}), ...(model.voice_settings && fields.voiceSettings ? { voice_settings: fields.voiceSettings } : {}),
        } : {
          aspect, resolution, quality, ...(model.negative_prompt && fields.negative.trim() ? { negative_prompt: fields.negative.trim() } : {}),
          ...(kind === "image" ? { count: Math.min(fields.count, model.max_count) } : { duration, audio: model.audio_option && fields.audio, image_asset_id: model.image_input ? fields.image : null }),
        }),
      });
    } catch (reason) { setError(errorText(reason)); } finally { setBusy(false); }
  };

  return <form className="generation-form" onSubmit={event => void submit(event)} noValidate>
    <label className="form-field"><span>Model</span><select value={chosen.key} onChange={event => setKey(event.target.value)}>{overview.providers.filter(provider => options.some(option => option.provider.id === provider.id)).map(provider => <optgroup key={provider.id} label={`${provider.name}${provider.status === "ready" ? "" : ` · ${STATUS_TEXT[provider.status]}`}`}>{provider.models.filter(item => item.kind === kind).map(item => <option key={item.id} value={choiceKey({ provider: provider.id, model: item.id })}>{item.label}</option>)}</optgroup>)}</select></label>
    <p className="field-hint">{model.description}{model.paid_only ? ". Needs a Gemini account with billing turned on" : ""}{kind === "speech" && chosen.provider.id === "google" ? ". Long text is recorded in parts and joined" : ""}</p>
    {!ready && <div className="production-note warning" role="status">{chosen.provider.name}: {STATUS_TEXT[chosen.provider.status]}. <button type="button" className="secondary-button" onClick={onOpenSettings}>Open settings</button></div>}
    {segments.length > 0 && <label className="form-field"><span>Text from the storyboard</span><select value={fields.segment ?? ""} onChange={event => { const row = segments.find(item => item.id === Number(event.target.value)); set(row ? { segment: row.id, prompt: row.text } : { segment: null }); }}><option value="">Write my own</option>{segments.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>}
    <label className="form-field"><span>{kind === "speech" ? "Script" : "Prompt"}</span><textarea dir="auto" rows={kind === "speech" ? 9 : 5} value={fields.prompt} placeholder={PLACEHOLDER[kind]} aria-invalid={tooLong} onChange={event => set({ prompt: event.target.value })} /></label>
    <p className={`field-hint counter${tooLong ? " over" : ""}`}>{fields.prompt.length.toLocaleString()} of {model.max_prompt.toLocaleString()} characters</p>
    {model.negative_prompt && <label className="form-field"><span>Leave out (negative prompt)</span><input value={fields.negative} maxLength={1000} placeholder="text, watermark, blur" onChange={event => set({ negative: event.target.value })} /></label>}
    {model.image_input && <label className="form-field"><span>Start from a picture</span><select value={fields.image ?? ""} onChange={event => set({ image: event.target.value ? Number(event.target.value) : null })}><option value="">No, from the text only</option>{images.map(image => <option key={image.id} value={image.id}>{image.name}</option>)}</select></label>}
    <div className="field-grid">
      {aspects.length > 0 && <label className="form-field"><span>Aspect ratio</span><select value={aspect ?? ""} onChange={event => set({ aspect: event.target.value })}>{aspects.map(item => <option key={item}>{item}</option>)}</select></label>}
      {model.resolutions.length > 0 && <label className="form-field"><span>Resolution</span><select value={resolution ?? ""} disabled={model.resolutions.length === 1} onChange={event => set({ resolution: event.target.value })}>{model.resolutions.map(item => <option key={item}>{item}</option>)}</select></label>}
      {model.qualities.length > 0 && <label className="form-field"><span>Quality</span><select value={quality ?? ""} onChange={event => set({ quality: event.target.value })}>{model.qualities.map(item => <option key={item}>{item}</option>)}</select></label>}
      {kind === "image" && model.max_count > 1 && <label className="form-field"><span>How many</span><select value={Math.min(fields.count, model.max_count)} onChange={event => set({ count: Number(event.target.value) })}>{Array.from({ length: model.max_count }, (_, index) => <option key={index}>{index + 1}</option>)}</select></label>}
      {model.durations.length > 0 && <label className="form-field"><span>Length</span><select value={duration ?? ""} onChange={event => set({ duration: Number(event.target.value) })}>{model.durations.map(item => <option key={item} value={item}>{item} seconds</option>)}</select></label>}
    </div>
    {model.audio_option && <label className="check-field"><input type="checkbox" checked={fields.audio} onChange={event => set({ audio: event.target.checked })} /> Generate sound too (may cost more)</label>}
    {kind === "speech" && <>
      <label className="form-field"><span>Voice</span><select value={voice?.id ?? ""} disabled={!voices?.length} onChange={event => set({ voice: event.target.value })}>{!voices && <option value="">{ready ? "Loading voices…" : "Add an API key to see voices"}</option>}{voices?.map(item => <option key={item.id} value={item.id}>{item.name}{item.description ? ` · ${item.description}` : ""}</option>)}</select></label>
      {voices?.length === 0 && <button type="button" className="secondary-button" onClick={loadVoices}>Load voices again</button>}
      {model.style && <label className="form-field"><span>How to say it</span><input value={fields.style} maxLength={500} placeholder="Calm and measured, like a documentary narrator" onChange={event => set({ style: event.target.value })} /></label>}
      {model.language && <label className="form-field"><span>Language code (optional)</span><input value={fields.language} maxLength={3} placeholder={language.slice(0, 2) || "en"} aria-invalid={!languageValid} onChange={event => set({ language: event.target.value.toLowerCase() })} /></label>}
      {model.speed && <Slider label="Speed" unit="×" min={model.speed[0]} max={model.speed[1]} step={0.05} normal={1} value={speed} onChange={value => set({ speed: value })} />}
      {model.voice_settings && <details><summary>Voice settings</summary><label className="check-field"><input type="checkbox" checked={fields.voiceSettings !== null} onChange={event => set({ voiceSettings: event.target.checked ? NEUTRAL_VOICE : null })} /> Adjust this voice</label>{fields.voiceSettings && ([["stability", "Stability"], ["similarity_boost", "Similarity"], ["style", "Style"]] as const).map(([name, label]) => <Slider key={name} label={label} unit="%" min={0} max={100} step={5} value={(fields.voiceSettings![name] ?? 0) * 100} onChange={value => set({ voiceSettings: { ...fields.voiceSettings!, [name]: value / 100 } })} />)}</details>}
    </>}
    {error && <p className="form-error" role="alert">{error}</p>}
    <button className="primary-button wide" disabled={busy || !ready || tooLong || (kind === "speech" && !voice)}>{busy ? "Starting…" : `Generate ${NOUN[kind]}`}</button>
    <p className="field-hint">Your text{model.image_input ? " and start picture are" : " is"} sent to {chosen.provider.name} and billed to your account there.</p>
  </form>;
}
