import type { Scene } from "../../types/geo";
import { project, REFERENCE, unit, worldSize, type View } from "./camera";
import world from "./data/worldCountries.json";

/** Draws a map scene on a canvas from any camera position, with the looks used by the exported video (`services/graphics.py`). */

type Shape = { path: Path2D; fill: string; opacity: number; stroke: string; strokeWidth: number };
type Pin = { point: [number, number]; radius: number; color: string; label: string };
export type PinnedPicture = { image: HTMLImageElement; point: [number, number]; width: number; opacity: number };
export type MapArt = { countries: Path2D[]; regions: Shape[]; routes: { path: Path2D; color: string; width: number; style: string }[]; markers: Pin[] };

function trace(path: Path2D, points: number[][]) {
  points.forEach(([lon, lat], index) => { const [x, y] = unit(lon, lat); if (index) path.lineTo(x, y); else path.moveTo(x, y); });
}

function shapeOf(geojson: GeoJSON.GeoJsonObject): Path2D {
  const path = new Path2D();
  const add = (item: GeoJSON.GeoJsonObject | null) => {
    if (!item) return;
    if (item.type === "FeatureCollection") (item as GeoJSON.FeatureCollection).features.forEach(add);
    else if (item.type === "Feature") add((item as GeoJSON.Feature).geometry);
    else if (item.type === "GeometryCollection") (item as GeoJSON.GeometryCollection).geometries.forEach(add);
    else if (item.type === "Polygon") for (const ring of (item as GeoJSON.Polygon).coordinates) { trace(path, ring); path.closePath(); }
    else if (item.type === "MultiPolygon") for (const polygon of (item as GeoJSON.MultiPolygon).coordinates) for (const ring of polygon) { trace(path, ring); path.closePath(); }
  };
  add(geojson);
  return path;
}

let countryShapes: Path2D[] | null = null;
const countries = () => countryShapes ??= (world as unknown as GeoJSON.FeatureCollection).features.map(shapeOf);

/** Prepares everything visible in a scene once, so that each frame only has to be painted. */
export function mapArt(scene: Scene): MapArt {
  const hiddenTypes = new Set(scene.layers.filter(layer => !layer.visible).map(layer => layer.layer_type)), hiddenLayers = new Set(scene.layers.filter(layer => !layer.visible).map(layer => layer.id));
  const shown = <T,>(type: string, items: T[]) => hiddenTypes.has(type) ? [] : items;
  return {
    countries: shown("base", countries()),
    regions: shown("regions", scene.regions.filter(region => region.visible)).map(region => ({ path: shapeOf(region.geojson), fill: region.fill_color, opacity: region.fill_opacity ?? 0.35, stroke: region.stroke_color ?? region.fill_color, strokeWidth: region.stroke_width ?? 1 })),
    routes: shown("routes", scene.routes.filter(route => route.points.length > 1)).map(route => { const path = new Path2D(); trace(path, route.points); return { path, color: route.color, width: (route.width ?? 3) * 1.3, style: route.line_style ?? "solid" }; }),
    markers: shown("markers", scene.markers.filter(marker => marker.visible && !(marker.layer_id !== null && hiddenLayers.has(marker.layer_id)))).map(marker => ({ point: unit(marker.longitude, marker.latitude), radius: Math.max(3, (marker.size ?? 10) * 0.7), color: marker.color, label: hiddenTypes.has("labels") ? "" : marker.label })),
  };
}

export function drawMap(context: CanvasRenderingContext2D, art: MapArt, pictures: PinnedPicture[], view: View, width: number, height: number) {
  const scale = Math.max(width, height) / REFERENCE, size = worldSize(view, width, height), reach = Math.hypot(width, height) / 2 / size;
  // The world repeats sideways; each copy that reaches the picture is drawn.
  const copies: number[] = [];
  for (let copy = Math.floor(view.x - reach); copy <= Math.floor(view.x + reach); copy++) copies.push(copy);
  context.setTransform(1, 0, 0, 1, 0, 0);
  context.globalAlpha = 1;
  context.fillStyle = "#15201f";
  context.fillRect(0, 0, width, height);
  context.lineJoin = context.lineCap = "round";

  for (const copy of copies) {
    context.setTransform(1, 0, 0, 1, width / 2, height / 2);
    context.rotate(-view.bearing * Math.PI / 180);
    context.scale(size, size);
    context.translate(copy - view.x, -view.y);
    const px = scale / size;
    // Borders lie outside the shapes, so they are painted first at double width and then covered.
    context.strokeStyle = "#546d69"; context.fillStyle = "#253532"; context.lineWidth = 1.3 * px;
    for (const shape of art.countries) { context.stroke(shape); context.fill(shape, "evenodd"); }
    for (const region of art.regions) {
      context.strokeStyle = region.stroke; context.fillStyle = region.fill; context.lineWidth = region.strokeWidth * px;
      context.globalAlpha = region.opacity; context.fill(region.path, "evenodd");
      context.globalAlpha = 1; if (region.strokeWidth) context.stroke(region.path);
    }
    for (const route of art.routes) {
      const line = route.width * px;
      context.strokeStyle = route.color; context.lineWidth = line;
      context.setLineDash(route.style === "dashed" ? [line * 5, line * 3] : route.style === "dotted" ? [line * 0.1, line * 2.2] : []);
      context.stroke(route.path);
    }
    context.setLineDash([]);
  }

  context.setTransform(1, 0, 0, 1, 0, 0);
  context.font = `700 ${20 * scale / 1.33}px "Segoe UI", sans-serif`; context.textBaseline = "middle";
  for (const { point, radius, color, label } of art.markers) for (const copy of copies) {
    const [x, y] = project(view, width, height, [point[0] + copy, point[1]]), r = radius * scale;
    if (x < -width || x > 2 * width || y < -height || y > 2 * height) continue;
    context.beginPath(); context.arc(x, y, r + 1.2 * scale, 0, Math.PI * 2); context.fillStyle = "#f2f0e8"; context.fill();
    context.beginPath(); context.arc(x, y, r, 0, Math.PI * 2); context.fillStyle = color; context.fill();
    if (label) {
      context.strokeStyle = "#10130f"; context.lineWidth = 3.2 * scale; context.strokeText(label, x + r + 7 * scale, y);
      context.fillStyle = "#f2f0e8"; context.fillText(label, x + r + 7 * scale, y);
    }
  }
  for (const { image, point, width: percent, opacity } of pictures) {
    if (!image.naturalWidth) continue;
    const near = view.x + ((point[0] - view.x + 0.5) % 1 + 1) % 1 - 0.5, [x, y] = project(view, width, height, [near, point[1]]);
    const wide = width * percent / 100, tall = wide * image.naturalHeight / image.naturalWidth;
    context.globalAlpha = opacity; context.drawImage(image, x - wide / 2, y - tall - 14 * scale, wide, tall); context.globalAlpha = 1;
  }
}
