import { useCallback, useEffect, useState, type FormEvent } from "react";
import type { AiModel, AiOverview, AiProvider, AiUsage, TextSettings, Backup, BackendStatus, DatabaseStatus, GenerationKind } from "../../types/studio";
import { errorText, formatSize } from "../production/productionApi";
import { choiceKey, modelOptions, STATUS_TEXT, studioApi } from "../studio/studioApi";
import { backupDate, settingsApi } from "./settingsApi";
import "./settings.css";

export const backendLabel = (state: BackendStatus["state"]) => ({ starting: "Starting", ready: "Connected", stopping: "Stopping", stopped: "Disconnected", error: "Error" })[state];
const KINDS: [GenerationKind, string][] = [["image", "Pictures"], ["video", "Video"], ["speech", "Narration"]];

export function Settings({ backend, refresh, retry, onRestored }: { backend: BackendStatus; refresh: () => Promise<void>; retry: () => void; onRestored: (status: BackendStatus) => void }) {
  const [info, setInfo] = useState<{ version: string; portable: boolean } | null>(null), ready = backend.state === "ready";
  useEffect(() => { settingsApi.info().then(row => setInfo(row ?? null)).catch(() => { /* The version is only informative. */ }); }, []);
  return <section className="content placeholder-content settings-page"><div className="eyebrow"><span className="eyebrow-line" /> WORKSPACE</div><h1>Settings<span className="heading-period">.</span></h1><p className="welcome-subtitle">AI providers, backups, and the local backend.</p>
    {ready && <Providers />}
    <Data ready={ready} onRestored={onRestored} />
    <div className="settings-status"><div className="section-heading"><div><h2>Local backend</h2><p>Connection and database status for this desktop session.</p></div><button className="secondary-button" onClick={() => void refresh()}>Refresh status</button></div><div className="settings-status-row"><span className={`state-indicator ${backend.state}`} /><div><strong>{backendLabel(backend.state)}</strong><small>Database {backend.database_ready ? "ready" : "not ready"}</small></div>{(backend.state === "error" || backend.state === "stopped") && <button className="secondary-button" onClick={retry}>Retry backend</button>}</div>{backend.error && <p className="settings-error" role="status">{backend.error}</p>}
      <p className="settings-note">Backend credentials and internal diagnostics are not shown here. <button className="text-button inline" onClick={() => void settingsApi.openFolder("logs")}>Open the log folder</button></p>{info?.version && <p className="settings-note">GeoChronicle {info.version}{info.portable ? " · portable, data is kept beside the program" : ""}</p>}</div>
  </section>;
}

// ── AI providers ────────────────────────────────────────────────────────────

function Providers() {
  const [overview, setOverview] = useState<AiOverview | null>(null), [error, setError] = useState("");
  const load = useCallback(() => { setError(""); studioApi.providers().then(row => { if (row?.providers) setOverview(row); }).catch(reason => setError(errorText(reason))); }, []);
  useEffect(load, [load]);
  const update = async (task: () => Promise<AiOverview | void>) => { setError(""); try { const row = await task(); if (row) setOverview(row); else load(); return true; } catch (reason) { setError(errorText(reason)); return false; } };
  const main = overview?.providers.find(provider => provider.id === "google");
  return <div className="settings-status"><div className="section-heading"><div><h2>AI providers</h2><p>One Google Gemini key covers research, scripts, pictures, video, and narration. Keys are stored in {overview?.credential_store ?? "Windows Credential Manager"} and never shown again.</p></div></div>
    {error && <p className="settings-error" role="alert">{error}</p>}
    {overview?.credential_store_problem && <p className="settings-error" role="alert">{overview.credential_store_problem}</p>}
    {!overview && !error && <p role="status" className="settings-note">Loading providers…</p>}
    {main && overview && <ProviderCard provider={main} onChange={update} text={overview.text} />}
    {main && <Usage />}
    {overview && <div className="provider-group"><h3>Optional providers</h3><p className="settings-note">Only needed if you prefer one of them for a task. Keys and choices you saved earlier still work.</p></div>}
    {overview?.providers.filter(provider => provider !== main).map(provider => <ProviderCard key={provider.id} provider={provider} onChange={update} />)}
    {overview && <div className="provider-card"><div className="provider-title"><div><strong>Tavily</strong><small>Optional · finds sources for research</small></div><span className={`provider-state ${overview.research_key ? "ready" : "no_key"}`}>{overview.research_key ? "Key saved" : STATUS_TEXT.no_key}</span></div><KeyForm name="tavily" label="Tavily" hasKey={overview.research_key} onChange={update} /></div>}
    {overview && <div className="provider-defaults"><h3>Preferred models</h3><p className="settings-note">Chosen first in AI Studio.</p><div className="field-grid">{KINDS.map(([kind, label]) => <label className="form-field" key={kind}><span>{label}</span><select value={overview.defaults[kind] ? choiceKey(overview.defaults[kind]!) : ""} onChange={event => { const [provider, model] = event.target.value.split("|"); void update(() => studioApi.setDefault(kind, model ? { provider, model } : null)); }}><option value="">First available</option>{modelOptions(overview, kind).map(option => <option key={option.key} value={option.key}>{option.provider.name} · {option.model.label}</option>)}</select></label>)}</div></div>}
  </div>;
}

type Update = (task: () => Promise<AiOverview | void>) => Promise<boolean>;

function ProviderCard({ provider, onChange, text }: { provider: AiProvider; onChange: Update; text?: TextSettings }) {
  const [checking, setChecking] = useState(false), kinds = KINDS.filter(([kind]) => provider.models.some(model => model.kind === kind)).map(([, label]) => label);
  const variable = provider.key_source && provider.key_source !== "saved" ? provider.key_source : null, seen = provider.last_check?.ok ? provider.last_check.models : null;
  const limits = (model: { id: string; paid_only?: boolean }) => [model.paid_only ? "needs billing" : "", seen && !seen.includes(model.id) ? "not offered to this key" : ""];
  const check = async () => { setChecking(true); await onChange(() => studioApi.check(provider.id)); setChecking(false); };
  return <div className="provider-card"><div className="provider-title"><div><strong>{provider.name}</strong><small>{provider.id === "google" ? ["Main provider", "Text", ...kinds].join(" · ") : ["Optional", ...kinds].join(" · ")}</small></div><span className={`provider-state ${provider.status}`}>{STATUS_TEXT[provider.status]}</span></div>
    {provider.problem && <p className="settings-error">{provider.problem}</p>}
    <KeyForm name={provider.credential} label={provider.name} hasKey={provider.has_key && !variable} onChange={onChange} />
    {variable && <p className="settings-note">Using the key from the environment variable {variable}. A key saved here takes its place.</p>}
    <div className="provider-actions"><label className="check-field"><input type="checkbox" checked={provider.enabled} onChange={event => void onChange(() => studioApi.setEnabled(provider.id, event.target.checked))} /> Use this provider</label>{provider.has_key && <button className="secondary-button" disabled={checking} onClick={() => void check()}>{checking ? "Testing…" : "Test connection"}</button>}</div>
    {provider.last_check && <p className={provider.last_check.ok ? "settings-note" : "settings-error"} role="status">{provider.last_check.ok ? "The key was accepted" : provider.last_check.message}{provider.last_check.ok && provider.last_check.message ? `. ${provider.last_check.message}` : ""} · {new Date(provider.last_check.checked_at).toLocaleString()}</p>}
    {text && <div className="provider-defaults"><h3>Text models</h3><p className="settings-note">Which Gemini model writes each kind of text. If a model is withdrawn, a cheaper one takes over and tells you.</p><div className="field-grid">{text.tasks.map(task => <label className="form-field" key={task.id}><span>{task.label}</span><select value={task.model} onChange={event => void onChange(() => studioApi.setTextModel(task.id, event.target.value))}>{text.models.map(model => <option key={model.id} value={model.id}>{[model.label, model.id === text.default ? "recommended" : "", ...limits(model)].filter(Boolean).join(" · ")}</option>)}</select></label>)}</div></div>}
    {provider.id === "google" && <p className="settings-note">Pictures and video need a Gemini account with billing turned on. With a free account, Google may use what you send to improve its products, and people may read it, so do not send private material. Google allows the Gemini API only for adults.</p>}
    <details><summary>Models and what they can do</summary><ul className="model-list">{[...(text?.models ?? []).map(model => ({ ...NO_LIMITS, ...model })), ...provider.models].map((model: Pick<AiModel, "id" | "label" | "description" | "resolutions" | "durations" | "image_input" | "negative_prompt" | "paid_only">) => <li key={model.id}><strong>{model.label}</strong> <small>{[model.description, model.resolutions.join(", "), model.durations.length ? `${model.durations[0]}–${model.durations[model.durations.length - 1]} s` : "", model.image_input ? "accepts a start picture" : "", model.negative_prompt ? "negative prompt" : "", ...limits(model)].filter(Boolean).join(" · ")}</small></li>)}</ul><p className="settings-note">Create a key at {provider.key_url.replace("https://", "")}</p></details>
  </div>;
}

const NO_LIMITS = { resolutions: [], durations: [], image_input: false, negative_prompt: false };

function Usage() {
  const [usage, setUsage] = useState<AiUsage | null>(null);
  useEffect(() => { studioApi.usage().then(row => setUsage(row ?? null)).catch(() => { /* Counts are only informative. */ }); }, []);
  if (!usage?.models?.length) return null;
  return <div className="provider-usage"><h3>Gemini use this month</h3><table><thead><tr><th scope="col">Model</th><th scope="col">Requests</th><th scope="col">Tokens sent</th><th scope="col">Tokens received</th></tr></thead><tbody>{usage.models.map(row => <tr key={row.model}><th scope="row">{row.label}</th><td>{row.requests.toLocaleString()}</td><td>{row.input_tokens.toLocaleString()}</td><td>{row.output_tokens.toLocaleString()}</td></tr>)}</tbody></table><p className="settings-note">Counted on this computer. Google AI Studio shows what you are charged.</p></div>;
}

function KeyForm({ name, label, hasKey, onChange }: { name: string; label: string; hasKey: boolean; onChange: Update }) {
  const [key, setKey] = useState(""), [busy, setBusy] = useState(false);
  const save = async (event: FormEvent) => { event.preventDefault(); setBusy(true); if (await onChange(() => studioApi.saveKey(name, key))) setKey(""); setBusy(false); };
  return <form className="key-form" onSubmit={event => void save(event)}><input type="password" autoComplete="off" spellCheck={false} aria-label={`${label} API key`} placeholder={hasKey ? "A key is saved. Enter a new one to replace it" : "Paste an API key"} value={key} onChange={event => setKey(event.target.value)} /><button className="secondary-button" disabled={busy || key.trim().length < 8}>Save key</button>{hasKey && <button type="button" className="text-button" disabled={busy} onClick={() => { if (window.confirm(`Remove the saved ${label} key from this computer?`)) void onChange(() => studioApi.deleteKey(name)); }}>Remove key</button>}</form>;
}

// ── Backups ─────────────────────────────────────────────────────────────────

function Data({ ready, onRestored }: { ready: boolean; onRestored: (status: BackendStatus) => void }) {
  const [status, setStatus] = useState<DatabaseStatus | null>(null), [backups, setBackups] = useState<Backup[]>([]), [busy, setBusy] = useState(false), [error, setError] = useState(""), [message, setMessage] = useState("");
  const load = useCallback(() => {
    settingsApi.backups().then(rows => setBackups(rows ?? [])).catch(reason => setError(errorText(reason)));
    if (ready) settingsApi.database().then(row => setStatus(row ?? null)).catch(reason => setError(errorText(reason))); else setStatus(null);
  }, [ready]);
  useEffect(load, [load]);
  const attempt = async (task: () => Promise<void>, done: string) => { setBusy(true); setError(""); setMessage(""); try { await task(); setMessage(done); } catch (reason) { setError(errorText(reason)); } finally { setBusy(false); load(); } };
  const label = (backup: Backup) => backupDate(backup.name)?.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) ?? backup.name;
  const restore = (backup: Backup) => { if (window.confirm(`Restore the backup from ${label(backup)}? Projects, scripts, maps, and timelines return to that moment. The current database is kept in the backup folder.`)) void attempt(async () => onRestored(await settingsApi.restore(backup.name)), "Backup restored."); };
  return <div className="settings-status"><div className="section-heading"><div><h2>Your data</h2><p>Projects are saved on this device. Backups hold the project database; copy the data folder as well to keep media.</p></div><button className="secondary-button" onClick={() => void settingsApi.openFolder("data").catch(reason => setError(errorText(reason)))}>Open data folder</button></div>
    {error && <p className="settings-error" role="alert">{error}</p>}{message && <p className="settings-note" role="status">{message}</p>}
    {status && <div className="settings-status-row"><span className={`state-indicator ${status.problems?.length ? "error" : "ready"}`} /><div><strong>{status.problems?.length ? "The database has problems" : "The database is sound"}</strong><small>{formatSize(status.size_bytes ?? 0)}{status.problems?.length ? ` · ${status.problems[0]}` : ""}</small></div><button className="secondary-button" disabled={busy} onClick={() => void attempt(() => settingsApi.createBackup(), "Backup created.")}>{busy ? "Working…" : "Back up now"}</button></div>}
    {backups.length ? <ul className="backup-list">{backups.map(backup => <li key={backup.name}><span><strong>{label(backup)}</strong><small>{backup.reason === "manual" ? "Made by you" : "Before an update"} · {formatSize(backup.size_bytes)}</small></span><button className="text-button" disabled={busy} aria-label={`Restore the backup from ${label(backup)}`} onClick={() => restore(backup)}>Restore…</button></li>)}</ul> : <p className="settings-note">No backups yet. One is made automatically before an update changes the database.</p>}
  </div>;
}
