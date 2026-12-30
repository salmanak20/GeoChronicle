# Camera keyframes

The data and formulas behind moving maps, for developers. The user's guide is [MAP-CAMERA.md](MAP-CAMERA.md).

## Data

A map scene (`geo_scenes`) has a nullable JSON column `camera`. Without it the map is still, as in earlier versions.

```json
{"keyframes": [
  {"time_ms": 0, "lat": 48.0, "lon": 10.0, "zoom": 3.0, "bearing": 0, "easing": "smooth", "path": "direct"},
  {"time_ms": 6000, "lat": 41.9, "lon": 12.5, "zoom": 6.5, "bearing": 0, "easing": "smooth", "path": "fly"}
]}
```

| Field | Rule |
| --- | --- |
| `time_ms` | The first is 0. The others follow in order, at least 100 ms apart, up to 10 minutes |
| `lat`, `lon` | −85 to 85, −180 to 180 |
| `zoom` | 0 to 18, for a frame whose long side is 800 pixels. The same zoom shows the same area at every resolution |
| `bearing` | −360 to 360 degrees |
| `easing` | How the camera arrives here: `linear`, `smooth`, `ease_in`, `ease_out` |
| `path` | The way here: `direct` or `fly` |

`easing` and `path` belong to the keyframe the camera arrives at, so the first one's are ignored. A camera has 1 to 50 keyframes.

## Formulas

Positions are Web Mercator coordinates from 0 to 1. For a moment between two keyframes, `t` is the share of time passed, after easing.

- **Direct:** zoom changes evenly. The center moves so that one point of the map stays still on screen, which looks like a plain zoom instead of a curve.
- **Fly:** the path of van Wijk and Nuij, *Smooth and efficient zooming and panning* (2003), with a curvature of 1.42.
- **Bearing** and **longitude** take the shorter way around.
- Before the first and after the last keyframe the camera stands still.

## Preview and export

| | Code |
| --- | --- |
| Export | `services/camera.py`, drawn by `services/map_render.py` |
| Preview | `features/geo/camera.ts`, drawn by `mapArt.ts` and `MapCanvas.tsx` |
| Agreed values | `packages/contracts/map-camera.json`, checked by `test_map_camera.py` and `camera.test.ts` |

When changing a formula, change both sides and the contract.

The renderer computes every frame from its own time: frame *n* of a clip shows the map at `source_in + n × 1000 / fps` milliseconds. No state is carried from frame to frame, so the same project always gives the same pictures, and a preview of any part equals that part of the full video. Frames go to a lossless FFV1 file in parts of 90, several at a time, which the render then uses like any other clip.

## Presets

Built-in presets are functions in `services/camera.py`. They return ordinary keyframes fitted to the scene and to the project's aspect ratio. `POST /geo/scenes/{id}/camera/preset` returns keyframes without saving them. Saved presets are stored in `camera_presets` and belong to no project.
