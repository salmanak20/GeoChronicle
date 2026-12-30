import { invoke } from "@tauri-apps/api/core";
import type { Camera, CameraPresets, MapPicture, SavedCamera, Scene } from "../../types/geo";

export type PresetTarget = { preset: string; duration_ms: number; country?: string; region_id?: number; route_id?: number; marker_id?: number };

export const geoApi = {
  scene: (projectId: number, sceneId: number) => invoke<Scene>("get_geo_scene", { projectId, sceneId }),
  save: (projectId: number, sceneId: number, payload: { camera?: Camera | null; overlays?: MapPicture[] }) => invoke<Scene>("update_geo_scene", { projectId, sceneId, payload }),
  presets: () => invoke<CameraPresets>("list_camera_presets"),
  build: (projectId: number, sceneId: number, payload: PresetTarget) => invoke<Camera>("build_camera", { projectId, sceneId, payload }),
  buildSaved: (projectId: number, sceneId: number, presetId: number, recentre: boolean) => invoke<Camera>("build_saved_camera", { projectId, sceneId, presetId, recentre }),
  savePreset: (name: string, camera: Camera) => invoke<SavedCamera>("save_camera_preset", { name, camera }),
  deletePreset: (presetId: number) => invoke<void>("delete_camera_preset", { presetId }),
};
