import { useEffect, useState } from "react";
import type { Project } from "../../types/project";
import { projectApi } from "../projects/projectApi";
import { errorText } from "./productionApi";

export function ProjectPicker({ eyebrow, action, onSelect, onBack }: { eyebrow: string; action: string; onSelect: (project: Project) => void; onBack: () => void }) {
  const [projects, setProjects] = useState<Project[] | null>(null), [error, setError] = useState("");
  const load = () => { setError(""); projectApi.list({ page: 1, pageSize: 100, sortBy: "updated_at", sortOrder: "desc" }).then(page => setProjects(page.items)).catch(reason => setError(errorText(reason))); };
  useEffect(load, []);
  return <section className="content"><div className="eyebrow"><span className="eyebrow-line" /> {eyebrow}</div><h1>Choose a project<span className="heading-period">.</span></h1>
    {error && <div className="inline-error" role="alert"><span>{error}</span><button className="secondary-button" onClick={load}>Retry</button></div>}
    {!projects && !error && <p role="status" className="welcome-subtitle">Loading projects…</p>}
    {projects?.length === 0 && <div className="projects-empty"><h2>No projects yet</h2><p>Create a project first.</p><button className="secondary-button" onClick={onBack}>Go to projects</button></div>}
    {projects && projects.length > 0 && <div className="content-project-list">{projects.map(project => <button key={project.id} className="content-project" onClick={() => onSelect(project)}><strong>{project.name}</strong><span>{project.topic || "No topic yet"}</span><span>{action} →</span></button>)}</div>}
  </section>;
}
