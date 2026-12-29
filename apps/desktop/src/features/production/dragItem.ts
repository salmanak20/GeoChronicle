import type { DragEvent } from "react";
import type { MediaAsset, SourceMap, SourceScene, TextPreset, Track, TrackKind } from "../../types/production";

/** Material being dragged from a panel to the timeline. Browsers hide what is dragged until it is dropped, so it is kept here. */
export type DragItem = { type: "asset"; asset: MediaAsset } | { type: "scene"; scene: SourceScene } | { type: "map"; map: SourceMap } | { type: "text"; preset: TextPreset };

let current: DragItem | null = null;
export const draggedItem = () => current;

export const draggable = (item: DragItem) => ({
  draggable: true,
  onDragStart: (event: DragEvent) => { current = item; event.dataTransfer.effectAllowed = "copy"; event.dataTransfer.setData("text/plain", ""); },
  onDragEnd: () => { current = null; },
});

/** Whether a track takes an item. A video with sound can also be dropped on an audio track, for its sound alone. */
export function accepts(track: Track, item: DragItem): boolean {
  if (track.locked) return false;
  const kinds: TrackKind[] = item.type !== "asset" ? ["visual"] : item.asset.kind === "video" ? item.asset.has_audio ? ["visual", "audio"] : ["visual"] : item.asset.kind === "image" ? ["visual"] : item.asset.kind === "audio" ? ["audio"] : [];
  return kinds.includes(track.kind);
}
