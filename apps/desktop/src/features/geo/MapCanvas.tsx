import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import type { Scene } from "../../types/geo";
import { mediaUrl } from "../production/productionApi";
import { unit, viewAt, viewOf } from "./camera";
import { drawMap, mapArt, type PinnedPicture } from "./mapArt";

/** A live picture of a map at one moment of its camera move. */
export function MapCanvas({ scene, ms, projectId, className, style, label }: { scene: Scene; ms: number; projectId: number; className?: string; style?: CSSProperties; label: string }) {
  const canvas = useRef<HTMLCanvasElement>(null), [loaded, setLoaded] = useState(0), [size, setSize] = useState({ width: 0, height: 0 });
  const context = () => canvas.current?.getContext("2d") ?? null;
  const art = useMemo(() => typeof Path2D === "undefined" ? null : mapArt(scene), [scene]);
  const pictures = useMemo<PinnedPicture[]>(() => (scene.overlays ?? []).filter(picture => picture.visible).map(picture => {
    const image = new Image();
    image.onload = () => setLoaded(count => count + 1);
    image.src = mediaUrl(projectId, "asset", picture.asset_id);
    return { image, point: unit(picture.lon, picture.lat), width: picture.width, opacity: picture.opacity };
  }), [scene.overlays, projectId]);

  useEffect(() => {
    const element = canvas.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => setSize({ width: element.clientWidth, height: element.clientHeight }));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const element = canvas.current;
    if (!element || !art || !element.clientWidth) return;
    const dense = Math.min(2, window.devicePixelRatio || 1), width = Math.round(element.clientWidth * dense), height = Math.round(element.clientHeight * dense), target = context();
    if (!target) return;
    if (element.width !== width || element.height !== height) { element.width = width; element.height = height; }
    const view = scene.camera?.keyframes.length ? viewAt(scene.camera.keyframes, ms) : viewOf({ lat: scene.center_lat, lon: scene.center_lon, zoom: scene.zoom, bearing: 0 });
    drawMap(target, art, pictures, view, width, height);
  }, [art, pictures, loaded, size, scene, ms]);

  return <canvas ref={canvas} className={className} style={style} role="img" aria-label={label} />;
}
