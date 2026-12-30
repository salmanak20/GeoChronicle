import { useState } from "react";
import type { Clip, Effects, TextPreset, TimelineContent, TimelineDefaults, Track } from "../../types/production";
import type { Clock } from "./clock";
import type { MenuItem } from "./ContextMenu";
import { addChapter, addText, applyColorToAll, canSplit, closeGap, detachAudio, duplicateClip, editPoint, gapBefore, moveTrack, reorderClip, rippleRemove, splitClip } from "./editModel";
import { clipEnd, contentDuration, findClip, removeClip, removeTrack, trimEnd, trimStart, updateClip, updateTrack, type AssetMap } from "./timelineModel";

type Options = { content: TimelineContent | null; assets: AssetMap; defaults: TimelineDefaults | null; clock: Clock; selected: string | null; commit: (content: TimelineContent, merge?: boolean) => void; select: (uid: string | null) => void };
export type Editing = ReturnType<typeof useEditing>;

/** Every clip and track command, shared by the toolbar, the menus, and the keyboard. */
export function useEditing({ content, assets, defaults, clock, selected, commit, select }: Options) {
  const [copied, setCopied] = useState<Effects | null>(null);
  const found = content && findClip(content, selected), locked = !found || found.track.locked;
  /** Apply an edit that produces a clip, and select it. */
  const pick = (result: { content: TimelineContent; uid: string }) => { commit(result.content); select(result.uid); };
  const edit = (uid: string | null | undefined, change: (content: TimelineContent, uid: string) => TimelineContent) => { if (content && uid) commit(change(content, uid)); };
  const remove = (uid = selected, ripple = false) => {
    if (!content || !uid || findClip(content, uid)?.track.locked) return;
    commit((ripple ? rippleRemove : removeClip)(content, uid)); select(null);
  };
  const split = (uid = selected) => { if (content && uid) pick(splitClip(content, uid, clock.time(), assets)); };
  const duplicate = (uid = selected) => { if (content && uid) pick(duplicateClip(content, uid)); };
  const trimTo = (side: "start" | "end") => { if (found && content && clock.time() > found.clip.start_ms - 1 && clock.time() < clipEnd(found.clip) + 1) commit((side === "start" ? trimStart : trimEnd)(content, found.clip.uid, clock.time(), assets)); };
  const setEffects = (uid: string, effects: Effects, merge = false) => { if (content) commit(updateClip(content, uid, { effects }), merge); };
  const confirmRemoveTrack = (track: Track) => { if (content && (!track.clips.length || window.confirm(`Remove “${track.name}” and its ${track.clips.length} ${track.clips.length === 1 ? "clip" : "clips"}?`))) commit(removeTrack(content, track.uid)); };
  const jump = (direction: -1 | 1) => { const point = content && editPoint(content, clock.time(), direction); if (point !== null) clock.seek(point); };
  const chapter = (at = clock.time()) => { if (content) commit(addChapter(content, at).content); };
  const title = (preset: TextPreset, at = clock.time(), text?: string) => {
    if (!content) return;
    const result = addText(content, preset, at, text, defaults?.text_styles[preset] ? { text_style: defaults.text_styles[preset] } : {}), added = findClip(result.content, result.uid)?.clip;
    pick(result);
    // Titles fade in, so at their first frame there would be nothing to see.
    if (added && !clock.playing()) { clock.setDuration(contentDuration(result.content)); clock.seek(added.start_ms + added.fade_in_ms); }
  };

  const clipMenu = (clip: Clip, track: Track): MenuItem[] => {
    if (!content) return [];
    const { previous, next } = findClip(content, clip.uid)!, asset = clip.asset_id === null ? undefined : assets.get(clip.asset_id), off = track.locked, visual = track.kind === "visual";
    const sound = (clip.kind === "asset" || clip.kind === "narration") && asset?.has_audio;
    return [
      { label: "Split at playhead", keys: "S", disabled: off || !canSplit(clip, clock.time()), run: () => split(clip.uid) },
      { label: "Duplicate", keys: "Ctrl+D", disabled: off, run: () => duplicate(clip.uid) }, "divider",
      { label: "Move before previous clip", disabled: off || !previous, run: () => edit(clip.uid, (value, uid) => reorderClip(value, uid, -1)) },
      { label: "Move after next clip", disabled: off || !next, run: () => edit(clip.uid, (value, uid) => reorderClip(value, uid, 1)) },
      { label: "Close gap before", disabled: off || !gapBefore(content, clip.uid), run: () => edit(clip.uid, closeGap) }, "divider",
      ...(visual ? [{ label: "Copy effects", run: () => setCopied(clip.effects) }, { label: "Paste effects", disabled: off || !copied, run: () => copied && setEffects(clip.uid, { ...copied, transition: clip.effects.transition }) }] : []),
      ...(sound ? [{ label: clip.muted ? "Unmute" : "Mute", disabled: off, run: () => edit(clip.uid, (value, uid) => updateClip(value, uid, { muted: !clip.muted })) }] : []),
      ...(sound && visual ? [{ label: "Separate sound from picture", disabled: off || clip.muted, run: () => pick(detachAudio(content, clip.uid, assets)) }] : []),
      ...(visual || sound ? ["divider" as const] : []),
      { label: "Remove", keys: "Delete", disabled: off, danger: true, run: () => remove(clip.uid) },
      { label: "Remove and close gap", keys: "Shift+Delete", disabled: off, danger: true, run: () => remove(clip.uid, true) },
    ];
  };
  const trackMenu = (track: Track): MenuItem[] => {
    if (!content) return [];
    const canMove = (direction: "up" | "down") => moveTrack(content, track.uid, direction) !== content;
    return [
      { label: "Move track up", disabled: !canMove("up"), run: () => commit(moveTrack(content, track.uid, "up")) }, { label: "Move track down", disabled: !canMove("down"), run: () => commit(moveTrack(content, track.uid, "down")) }, "divider",
      { label: track.locked ? "Unlock track" : "Lock track", run: () => commit(updateTrack(content, track.uid, { locked: !track.locked })) },
      ...(track.kind === "audio" ? [{ label: track.duck ? "Stop lowering for narration" : "Lower while narration is heard", disabled: track.role === "narration", run: () => commit(updateTrack(content, track.uid, { duck: !track.duck })) }] : []), "divider",
      { label: "Remove track", danger: true, disabled: track.locked, run: () => confirmRemoveTrack(track) },
    ];
  };
  const laneMenu = (time: number): MenuItem[] => [
    { label: "Move playhead here", run: () => clock.seek(time) }, { label: "Add chapter here", run: () => chapter(time) }, { label: "Add section heading here", run: () => title("heading", time) },
  ];

  return { found, locked, copied, setCopied, setEffects, split, duplicate, remove, trimTo, jump, chapter, title, confirmRemoveTrack, clipMenu, trackMenu, laneMenu, applyColor: (effects: Effects) => { if (content) commit(applyColorToAll(content, effects)); } };
}
