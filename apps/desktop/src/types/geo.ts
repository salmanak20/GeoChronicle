export type Easing = "linear" | "smooth" | "ease_in" | "ease_out";
/** `easing` and `path` describe how the camera arrives at this keyframe. */
export type CameraKeyframe = { time_ms: number; lat: number; lon: number; zoom: number; bearing: number; easing: Easing; path: "direct" | "fly" };
export type Camera = { keyframes: CameraKeyframe[] };
export type MapPicture = { uid: string; asset_id: number; lat: number; lon: number; width: number; opacity: number; visible: boolean };

export type Marker = { id: number; label: string; latitude: number; longitude: number; color: string; size?: number; visible: boolean; layer_id: number | null };
export type Route = { id: number; name: string; points: number[][]; color: string; width?: number; line_style?: string };
export type Region = { id: number; name: string; geojson: GeoJSON.GeoJsonObject; fill_color: string; fill_opacity?: number; stroke_color?: string; stroke_width?: number; visible: boolean };
export type Layer = { id: number; name: string; layer_type: string; visible: boolean; locked: boolean; ordering: number };
export type StoryboardScene = { id: number; title: string; scene_number: number; storyboard_id?: number; storyboard_title?: string | null };
export type Scene = {
  id: number; name: string; storyboard_scene_id: number | null; storyboard_scene_info?: StoryboardScene | null; center_lat: number; center_lon: number; zoom: number; bearing: number; pitch: number; aspect_ratio?: string;
  camera?: Camera | null; overlays?: MapPicture[]; markers: Marker[]; routes: Route[]; regions: Region[]; layers: Layer[];
};
export type Place = { id: number; name: string; description?: string | null; latitude: number; longitude: number; place_type: string };

export type PresetNeed = "country" | "content" | "marker" | "two_regions" | "route" | "two_markers";
export type CameraPreset = { id: string; name: string; description: string; needs: PresetNeed | null; duration_ms: number };
export type SavedCamera = { id: number; name: string; camera: Camera; duration_ms: number };
export type CameraPresets = { built_in: CameraPreset[]; saved: SavedCamera[]; countries: string[] };
