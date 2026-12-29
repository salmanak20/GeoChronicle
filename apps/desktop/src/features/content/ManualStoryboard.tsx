import { useState, type FormEvent } from "react";

export type StoryboardDetails = { title: string; description: string | null };
export type NewScene = { title: string; narration_text: string; description: string };

/** Creates a storyboard, or edits the details of a saved one when `initial` is given. */
export function StoryboardForm({ initial, busy, onSubmit, onCancel }: { initial?: { title: string | null; description: string | null }; busy: boolean; onSubmit: (details: StoryboardDetails) => Promise<boolean>; onCancel?: () => void }) {
  const [title, setTitle] = useState(initial?.title ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (title.trim()) void onSubmit({ title: title.trim(), description: description.trim() || null });
  };
  return <form className="scene-card storyboard-form" aria-label={initial ? "Storyboard details" : "New storyboard"} onSubmit={submit}>
    <label className="form-field"><span>Storyboard title</span><input value={title} maxLength={200} required onChange={event => setTitle(event.target.value)} /></label>
    <label className="form-field"><span>Storyboard description (optional)</span><textarea rows={2} value={description} maxLength={5000} onChange={event => setDescription(event.target.value)} /></label>
    <div className="content-actions"><button className={initial ? "secondary-button" : "primary-button"} disabled={busy || !title.trim()}>{busy ? "Saving…" : initial ? "Save storyboard details" : "Create storyboard"}</button>{onCancel && <button type="button" className="secondary-button" onClick={onCancel} disabled={busy}>Cancel</button>}</div>
  </form>;
}

export function NewSceneForm({ busy, onSubmit }: { busy: boolean; onSubmit: (scene: NewScene) => Promise<boolean> }) {
  const [title, setTitle] = useState("");
  const [narration, setNarration] = useState("");
  const [description, setDescription] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!title.trim()) return;
    if (await onSubmit({ title: title.trim(), narration_text: narration, description })) { setTitle(""); setNarration(""); setDescription(""); }
  };
  return <form className="scene-card storyboard-form" aria-label="Add a scene" onSubmit={event => void submit(event)}>
    <div className="scene-heading"><span>ADD A SCENE</span></div>
    <label className="form-field"><span>New scene title</span><input value={title} maxLength={200} required onChange={event => setTitle(event.target.value)} /></label>
    <label className="form-field"><span>New scene narration (optional)</span><textarea rows={3} value={narration} maxLength={12000} onChange={event => setNarration(event.target.value)} /></label>
    <label className="form-field"><span>New scene description (optional)</span><textarea rows={2} value={description} maxLength={8000} onChange={event => setDescription(event.target.value)} /></label>
    <div className="content-actions"><button className="primary-button" disabled={busy || !title.trim()}>{busy ? "Saving…" : "Add scene"}</button></div>
  </form>;
}
