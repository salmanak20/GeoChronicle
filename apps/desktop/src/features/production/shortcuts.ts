import { useEffect, useRef } from "react";
import type { Clock } from "./clock";
import { stepFrame } from "./editModel";
import type { Editing } from "./useEditing";

/** Keyboard shortcuts of the production workspace, as listed in its help. */
export const SHORTCUTS: [keys: string, action: string][] = [
  ["Space", "Play or pause"], ["← →", "One frame back or forward"], ["Shift + ← →", "One second back or forward"], ["↑ ↓", "Previous or next cut or chapter"], ["Home, End", "Start or end of the timeline"],
  ["S", "Split the selected clip at the playhead"], ["[ ]", "Trim the clip’s start or end to the playhead"], ["Ctrl + D", "Duplicate the clip"], ["Delete", "Remove the clip"], ["Shift + Delete", "Remove it and close the gap"],
  ["← → on a clip", "Move it 0.1 s, or 1 s with Shift"], ["Alt + ← → on a clip", "Change its length"], ["M", "Add a chapter at the playhead"], ["N", "Turn snapping on or off"], ["+ −", "Zoom the timeline, also Ctrl + mouse wheel"],
  ["Ctrl + Z, Ctrl + Y", "Undo, redo"], ["Ctrl + S", "Save now"],
];

const within = (event: KeyboardEvent, selector: string) => event.target instanceof HTMLElement && event.target.closest(selector) !== null;
/** Whether a key press belongs to a field or was already handled. */
export const isTyping = (event: KeyboardEvent) => event.defaultPrevented || within(event, "input,textarea,select,video,audio,[contenteditable]");

type Actions = { clock: Clock; editing: Editing; fps: number; duration: number; undo: () => void; redo: () => void; save: () => void; enabled: boolean };

export function useShortcuts(actions: Actions) {
  const latest = useRef(actions);
  latest.current = actions;
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const { clock, editing, fps, duration, undo, redo, save, enabled } = latest.current, key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
      if (event.ctrlKey && !event.altKey && key === "s") { event.preventDefault(); if (enabled) save(); return; }
      if (!enabled || isTyping(event) || event.altKey || event.metaKey) return;
      const seek = (time: number) => () => { clock.pause(); clock.seek(time); };
      const plain: Record<string, () => void> = {
        s: () => editing.split(), "[": () => editing.trimTo("start"), "]": () => editing.trimTo("end"), m: () => editing.chapter(), Delete: () => editing.remove(undefined, event.shiftKey), Backspace: () => editing.remove(undefined, event.shiftKey),
        ArrowLeft: seek(event.shiftKey ? clock.time() - 1000 : stepFrame(clock.time(), fps, -1)), ArrowRight: seek(event.shiftKey ? clock.time() + 1000 : stepFrame(clock.time(), fps, 1)),
        ArrowUp: () => editing.jump(-1), ArrowDown: () => editing.jump(1), Home: seek(0), End: seek(duration),
      };
      // A focused button already uses the space bar.
      if (!within(event, "button,summary")) plain[" "] = () => clock.playing() ? clock.pause() : clock.play();
      const withCtrl: Record<string, () => void> = { z: event.shiftKey ? redo : undo, y: redo, d: () => editing.duplicate() };
      const run = (event.ctrlKey ? withCtrl : plain)[key];
      if (run) { event.preventDefault(); run(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}
