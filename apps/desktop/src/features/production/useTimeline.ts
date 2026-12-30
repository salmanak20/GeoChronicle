import { useCallback, useEffect, useRef, useState } from "react";
import type { Issue, Timeline, TimelineContent, TimelineDefaults } from "../../types/production";
import { errorText, productionApi } from "./productionApi";

const AUTOSAVE_MS = 700, HISTORY = 100;
export type SaveState = "saved" | "dirty" | "saving" | "error";

const contentOf = (row: Timeline): TimelineContent => ({ name: row.name, subtitle_style: row.subtitle_style, export_settings: row.export_settings, tracks: row.tracks, chapters: row.chapters });

/** One open timeline: edits, undo history, and saving. Saves run one at a time and never drop later edits. */
export function useTimeline(projectId: number) {
  const [id, setId] = useState<number | null>(null), [content, setContent] = useState<TimelineContent | null>(null), [issues, setIssues] = useState<Issue[]>([]), [defaults, setDefaults] = useState<TimelineDefaults | null>(null);
  const [state, setState] = useState<SaveState>("saved"), [error, setError] = useState(""), [history, setHistory] = useState({ past: 0, future: 0 });
  const live = useRef<{ id: number; revision: number; content: TimelineContent; saved: TimelineContent } | null>(null);
  const past = useRef<TimelineContent[]>([]), future = useRef<TimelineContent[]>([]), merging = useRef(0), running = useRef<Promise<boolean> | null>(null);

  const open = useCallback((row: Timeline | null) => {
    const next = row && contentOf(row);
    live.current = row && next ? { id: row.id, revision: row.revision, content: next, saved: next } : null;
    past.current = []; future.current = [];
    setId(row?.id ?? null); setContent(next); setIssues(row?.issues ?? []); setDefaults(row?.defaults ?? null); setState("saved"); setError(""); setHistory({ past: 0, future: 0 });
  }, []);

  /** Resolves to true once everything on screen is stored. */
  const save = useCallback(async (): Promise<boolean> => {
    while (running.current) await running.current;
    const current = live.current;
    if (!current || current.content === current.saved) return true;
    const sending = current.content;
    setState("saving");
    running.current = productionApi.saveTimeline(projectId, current.id, current.revision, sending).then(row => {
      current.revision = row.revision; current.saved = sending;
      if (live.current === current) { setIssues(row.issues); setError(""); setState(current.content === sending ? "saved" : "dirty"); }
      return true;
    }).catch(reason => { if (live.current === current) { setError(errorText(reason)); setState("error"); } return false; });
    const ok = await running.current;
    running.current = null;
    return ok && (current.content === sending || live.current !== current) ? true : ok ? save() : false;
  }, [projectId]);

  const show = (next: TimelineContent) => {
    live.current!.content = next;
    setContent(next); setState("dirty"); setHistory({ past: past.current.length, future: future.current.length });
  };
  /** `merge` joins a run of small changes, such as dragging a slider, into one undo step. */
  const commit = useCallback((next: TimelineContent, merge = false) => {
    const current = live.current;
    if (!current || next === current.content || JSON.stringify(next) === JSON.stringify(current.content)) return;
    if (!merge || Date.now() - merging.current > 1000) past.current = [...past.current.slice(1 - HISTORY), current.content];
    merging.current = merge ? Date.now() : 0; future.current = [];
    show(next);
  }, []);
  const undo = useCallback(() => { merging.current = 0; const previous = past.current.pop(); if (previous && live.current) { future.current.push(live.current.content); show(previous); } }, []);
  const redo = useCallback(() => { const next = future.current.pop(); if (next && live.current) { past.current.push(live.current.content); show(next); } }, []);

  useEffect(() => {
    if (state !== "dirty") return;
    const timer = window.setTimeout(() => void save(), AUTOSAVE_MS);
    return () => window.clearTimeout(timer);
  }, [content, state, save]);
  // Leaving the workspace stores whatever has not been saved yet.
  useEffect(() => () => { void save(); }, [save]);

  return { id, content, issues, defaults, state, error, open, save, commit, undo, redo, canUndo: history.past > 0, canRedo: history.future > 0 };
}
