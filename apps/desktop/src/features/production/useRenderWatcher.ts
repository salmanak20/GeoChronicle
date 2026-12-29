import { useCallback, useEffect, useState } from "react";
import type { RenderJob } from "../../types/production";
import { productionApi } from "./productionApi";
import { isActive } from "./RenderPanel";

const POLL_MS = 500;

/** Follows the current render from any page, so leaving the workspace never hides its result. */
export function useRenderWatcher() {
  const [job, setJob] = useState<RenderJob | null>(null), [finished, setFinished] = useState<RenderJob | null>(null);
  const watch = useCallback((next: RenderJob) => setJob(next), []);
  const id = job?.id, projectId = job?.project_id, running = isActive(job);
  useEffect(() => {
    if (!running || id === undefined || projectId === undefined) return;
    let stopped = false;
    const timer = window.setInterval(() => {
      productionApi.renderJob(projectId, id).then(next => {
        if (stopped) return;
        setJob(next);
        if (!isActive(next) && next.status !== "cancelled" && next.kind === "final") setFinished(next);
      }).catch(reason => {
        // The project may have been deleted; anything else is retried on the next tick.
        if (!stopped && String(reason).includes("HTTP 404")) setJob(null);
      });
    }, POLL_MS);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [id, projectId, running]);
  return { job, watch, finished, dismiss: useCallback(() => setFinished(null), []) };
}
