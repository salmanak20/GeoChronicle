import { useCallback, useEffect, useRef, useState } from "react";
import type { AiTask, AnalysisReport, Claim, MapPlan, ScriptDocument, VerificationReport } from "../../types/content";
import { contentApi } from "./contentApi";

const POLL_MS = 2500;
const TASK_NAME = { script: "script", scenes: "storyboard", analysis: "analysis", fact_check: "script check" };
const VERDICTS = [["contradicted", "Contradicted"], ["possibly_inaccurate", "Possibly inaccurate"], ["unsupported", "No supporting claim"], ["supported", "Matches a sourced claim"]] as const;
const when = (task: AiTask) => new Date(task.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

/** The project's text tasks. They run in the backend, so they go on when this page is closed. */
export function useAiTasks(projectId: number | undefined, onFinished: (task: AiTask) => void) {
  const [tasks, setTasks] = useState<AiTask[]>([]), finished = useRef(onFinished), running = useRef(new Set<number>());
  finished.current = onFinished;
  const accept = useCallback((rows: AiTask[]) => {
    const ended = rows.filter(row => row.status !== "running" && running.current.has(row.id));
    running.current = new Set(rows.filter(row => row.status === "running").map(row => row.id));
    setTasks(rows);
    ended.forEach(row => finished.current(row));
  }, []);
  useEffect(() => {
    running.current = new Set(); setTasks([]);
    if (projectId === undefined) return;
    let active = true;
    contentApi.tasks(projectId).then(rows => { if (active) accept(rows ?? []); }).catch(() => { /* Reports are extra; the workspace works without them. */ });
    return () => { active = false; };
  }, [projectId, accept]);
  const working = tasks.some(task => task.status === "running");
  useEffect(() => {
    if (!working || projectId === undefined) return;
    let active = true;
    const timer = window.setInterval(() => { contentApi.tasks(projectId).then(rows => { if (active) accept(rows); }).catch(() => { /* The next poll tries again. */ }); }, POLL_MS);
    return () => { active = false; window.clearInterval(timer); };
  }, [working, projectId, accept]);
  const put = (task: AiTask) => { if (task.status === "running") running.current.add(task.id); else running.current.delete(task.id); setTasks(rows => rows.some(row => row.id === task.id) ? rows.map(row => row.id === task.id ? task : row) : [task, ...rows]); };
  return { tasks, put, drop: (id: number) => setTasks(rows => rows.filter(row => row.id !== id)) };
}

/** What the latest task of a kind is doing, or why it stopped. */
export function TaskState({ task, onCancel }: { task: AiTask | undefined; onCancel: (task: AiTask) => void }) {
  if (task?.status === "running") return <div className="task-state" role="status"><progress aria-label="Working" /><span>Writing the {TASK_NAME[task.task]}. This can take a few minutes, and you can keep working.</span><button className="secondary-button" onClick={() => onCancel(task)}>Cancel</button></div>;
  if (task?.status === "failed") return <p className="form-error">The last {TASK_NAME[task.task]} failed: {task.message}</p>;
  return task?.status === "completed" && task.message ? <p className="content-note">{task.message}</p> : null;
}

function ClaimRefs({ ids, claims }: { ids: number[]; claims: Claim[] }) {
  if (!ids.length) return null;
  return <ul className="claim-refs">{ids.map(id => { const claim = claims.find(row => row.id === id); return <li key={id}>Claim {id}{claim ? `: ${claim.text}` : ""}{claim && claim.verification_status === "unverified" ? " (not reviewed)" : ""}</li>; })}</ul>;
}

function Report({ task, first, title, onRemove, children }: { task: AiTask; first: boolean; title: string; onRemove: (task: AiTask) => void; children: React.ReactNode }) {
  return <details className="ai-report" open={first}><summary>{title} <small>{when(task)} · {task.model_name}</small></summary>{children}<button className="text-button" onClick={() => { if (window.confirm("Delete this report?")) onRemove(task); }}>Delete report</button></details>;
}

export function AnalysisReports({ tasks, claims, onRemove }: { tasks: AiTask[]; claims: Claim[]; onRemove: (task: AiTask) => void }) {
  return <>{tasks.map((task, index) => {
    const report = task.result as AnalysisReport;
    const basis = (value: string) => <span className={`claim-category ${value === "fact" ? "category-fact" : "category-interpretation"}`}>{value === "fact" ? "From your claims" : "Interpretation"}</span>;
    return <Report key={task.id} task={task} first={index === 0} title={report.title || "Analysis"} onRemove={onRemove}>
      <p dir="auto">{report.summary}</p>{report.context && <><h4>Historical context</h4><p dir="auto">{report.context}</p></>}
      {report.developments.length > 0 && <><h4>Developments</h4>{report.developments.map((row, key) => <div className="report-row" key={key}>{basis(row.basis)}<strong dir="auto">{[row.period, row.title].filter(Boolean).join(" · ")}</strong><p dir="auto">{row.description}</p><ClaimRefs ids={row.claim_ids} claims={claims} /></div>)}</>}
      {report.relationships.length > 0 && <><h4>How events are connected</h4>{report.relationships.map((row, key) => <div className="report-row" key={key}>{basis(row.basis)}<strong dir="auto">{row.cause} → {row.effect}</strong><p dir="auto">{row.explanation}</p><ClaimRefs ids={row.claim_ids} claims={claims} /></div>)}</>}
      {report.interpretations.length > 0 && <><h4>Competing interpretations</h4><ul>{report.interpretations.map((row, key) => <li key={key} dir="auto">{row}</li>)}</ul></>}
      {report.open_questions.length > 0 && <><h4>Open questions</h4><ul>{report.open_questions.map((row, key) => <li key={key} dir="auto">{row}</li>)}</ul></>}
    </Report>;
  })}</>;
}

export function VerificationReports({ tasks, claims, sections, onRemove }: { tasks: AiTask[]; claims: Claim[]; sections: ScriptDocument["sections"]; onRemove: (task: AiTask) => void }) {
  return <>{tasks.map((task, index) => {
    const { summary, findings } = task.result as VerificationReport, open = findings.filter(row => row.verdict !== "supported").length, titleOf = (key: string | null) => key === null ? "Not found word for word in the script" : sections.find(row => row.section_key === key)?.title ?? key;
    return <Report key={task.id} task={task} first={index === 0} title={`${open} ${open === 1 ? "statement" : "statements"} to look at`} onRemove={onRemove}>
      <p dir="auto">{summary}</p>
      {VERDICTS.map(([verdict, label]) => findings.filter(row => row.verdict === verdict).map((row, key) => <div className="report-row" key={`${verdict}-${key}`}><span className={`claim-status status-${verdict === "supported" ? "supported" : verdict === "contradicted" ? "contradicted" : "disputed"}`}>{label}</span><blockquote dir="auto">{row.quote}</blockquote><small>{titleOf(row.section_key)}</small><p dir="auto">{row.explanation}</p><ClaimRefs ids={row.claim_ids} claims={claims} /></div>))}
    </Report>;
  })}</>;
}

export function MapSuggestion({ plan, busy, onCreate }: { plan: MapPlan; busy: boolean; onCreate: () => void }) {
  return <div className="map-suggestion"><strong>Map suggestion</strong>{plan.instructions && <p dir="auto">{plan.instructions}</p>}
    {plan.places.length > 0 && <><p>{plan.places.map(place => place.name).join(plan.route ? " → " : " · ")}{plan.camera ? ` · camera: ${plan.camera.replace(/_/g, " ")}` : ""}</p><div className="content-actions"><button className="secondary-button" disabled={busy} onClick={onCreate}>Create map</button><small>The AI estimated these positions. Check each one on the map.</small></div></>}</div>;
}
