# GeoChronicle Architecture

## Status

This document describes GeoChronicle after Phase 9. Later sections extend earlier ones. Where an earlier phase describes something as future work, [Phase 8](#phase-8-production-release) says what was built.

## System shape

GeoChronicle is a modular monolith split across two local processes:

1. **Desktop process:** Tauri 2 and Rust provide the native Windows window, app lifecycle, scoped filesystem access, operating-system integration, and startup/shutdown of the backend sidecar. React, TypeScript, Vite, Tailwind CSS, and Zustand provide the user interface and its presentation state.
2. **Backend process:** A separately packaged Python 3.12 process using FastAPI owns product workflows, validation, project metadata, persistent jobs, provider adapters, and render orchestration. SQLAlchemy 2 and SQLite provide local persistence; Alembic manages schema changes; Pydantic validates API payloads.

The modules should remain in one product repository and be separated by explicit interfaces. Split into services only if product needs make that complexity worthwhile.

## Desktop/backend communication

Rust starts and supervises the Python sidecar and stops it when the desktop application exits. React requests domain operations through Tauri IPC; Rust sends typed requests to the local versioned FastAPI API, keeping the backend URL and launch token out of the webview. Job progress is polled. The API contract is represented by Pydantic schemas, Rust IPC types, and matching TypeScript interfaces.

The service is local-only: it binds to loopback and uses a per-launch secret for backend requests. The OS-assigned port is managed by Rust. Tauri exposes only the default core capability; no general filesystem or shell access is granted.

## Persistence and project files

- Store application settings, project catalog metadata, and durable job state in SQLite under the current user's application-data directory.
- Use Alembic migrations for database schema changes. Do not edit a production database schema by hand.
- Keep each user's project and media assets under a dedicated project directory at a user-selected local path. Keep generated assets, intermediate files, and final exports organized within that project, with clear cleanup/recovery rules.
- Store only references and metadata in SQLite when large binary files belong in the project directory. Resolve and validate paths at the backend boundary.
- Keep user data local by default. Any future sync or upload behavior must be an explicit product feature.

Project catalog metadata, research sessions/sources/claims, fact-check suggestions, versioned scripts, storyboards, and narration segments are stored in SQLite. Phase 6 adds media assets, production timelines, and render jobs; the files themselves live in the managed media folder.

## Background jobs and recovery

Long-running generation and rendering operations will run as persistent backend jobs instead of blocking API requests. Persist job type, state, progress, timestamps, safe error details, and recovery information. On restart, reconcile interrupted work and resume or mark it failed according to the operation's idempotency and available checkpoints. Send progress over WebSockets while keeping SQLite as the source of truth. Phase 6 renders are such jobs, with two simplifications: the desktop polls for progress twice a second, and an interrupted render is marked failed rather than resumed.

## AI provider adapters

Google Gemini is the main provider for text and media, through one client; see [Phase 9](#phase-9-gemini-as-the-main-ai-provider). Text research and content generation can also use narrow `SearchProvider` and `AIProvider` interfaces, with optional Tavily and OpenAI-compatible adapters. Provider selection and non-secret endpoints/model are stored in provider configuration; credentials are read server-side from Windows Credential Manager through keyring. Provider responses are validated and bounded before persistence. A request is repeated, a bounded number of times, only when repeating it is safe. Image, video, and speech generation use separate adapters, described under [Phase 8](#ai-generation).

Never place provider secrets in source code, frontend bundles, project documents, databases, or logs. Secret access goes through Windows Credential Manager via keyring and remains server-side. Provider requests are optional; tests use deterministic adapters and do not call paid services.

## Maps and media rendering

### Mapping technology decision (Phase 5)

Phase 5 evaluated **MapLibre GL JS** (`maplibre-gl` 6.19.0, BSD-3-Clause), **Leaflet** (`leaflet` 1.9.4, BSD-2-Clause), and custom SVG/Canvas renderers against Tauri WebView2 compatibility, offline support, low-RAM/integrated-graphics performance, dependency footprint, CSP safety, and maintainability:

- **Selected library:** **Leaflet 1.9.4** (`BSD-2-Clause`) with `@types/leaflet` (`MIT`) for the interactive Phase 5 Geographic Workspace.
- **Why Leaflet over MapLibre GL JS:**
  1. **Integrated graphics & low RAM:** Leaflet renders via DOM/SVG/HTML5 Canvas (`preferCanvas` supported) without requiring a WebGL2 context, avoiding GPU memory spikes and WebGL context loss on low-RAM Windows 11 integrated-graphics systems.
  2. **Tauri WebView2 & CSP compatibility:** Leaflet has zero runtime dependencies (`3.74 MB` unpacked vs `30.09 MB` and 20 transitive dependencies for `maplibre-gl`) and requires no `blob:` Web Workers or `'unsafe-eval'` CSP relaxations.
  3. **Offline-first local data:** Pairs cleanly with bundled **Natural Earth 1:110m Admin 0 Countries** reference GeoJSON (Public Domain, simplified to ~200 KB) for instant offline country/continent rendering and boundary selection without undocumented or unrestricted tile services.
  4. **Explicit lifecycle cleanup:** Map instances and layer groups are torn down deterministically (`map.remove()`) on scene switches and component unmount to prevent listener/DOM leaks.
- **Trade-offs & online/offline boundaries:** Leaflet is a 2D map engine and does not natively render 3D `bearing` rotation or `pitch` tilt. `GeoScene` still validates and persists `bearing` (`-180` to `180`) and `pitch` (`0` to `85`) for camera metadata and future rendering phases (such as MapLibre GL or FFmpeg scene composition in later milestones). Online raster tile layers are strictly optional/opt-in (off by default); when an optional tile URL fails or the app is offline, the workspace surfaces a clear status notice and falls back to the local Natural Earth vector base map.

### Media rendering

FFmpeg runs locally for composition, audio mixing, subtitles, and export, and FFprobe inspects inputs and checks results. The implemented pipeline is described under [Phase 6 video production](#phase-6-video-production) and [Phase 7 advanced editing](#phase-7-advanced-editing). Animated maps are described under [Phase 8](#animated-maps). Pitch is stored but not drawn.

## Security and operations

- No hardcoded API keys; never commit `.env` files or private credentials.
- Use Windows Credential Manager for future provider secrets.
- Bind local services to loopback and authenticate the desktop/backend session.
- Validate all external and inter-process input, including file paths, GeoJSON, and provider responses.
- Use structured logs with secret and personal-data redaction.
- Keep local projects in dedicated directories and apply explicit Tauri filesystem capabilities.
- Use bounded retries, timeouts, cleanup, and durable job recovery where appropriate.

The local API authentication, fixed-origin Tauri IPC, credential handling, and request validation described above are implemented for current workflows. Other constraints apply as remaining media features are added.

## Phase 4 research and content workflows

Authenticated `/api/v1/content` routes provide research-session status and provenance, claims linked to sources, reviewer decisions, AI fact-check suggestions (which never change verification status), structured script versions, section edits and approvals, storyboard scenes with project-scoped source/claim IDs, and narration segmentation. The UI calls these through explicit typed Rust commands; it cannot select arbitrary backend URLs or access the launch token. Startup migrates the schema and marks interrupted research sessions failed. Script edits revoke section approval and delete dependent narration. Narration is eligible only when a scene points to an approved script section.

External provider requests have configured timeouts and response-size bounds. Search sends the topic; the AI adapter receives that topic and returned excerpts. Results are persisted locally in SQLite. Secrets stay in the OS credential store and are never accepted from the React configuration form.

## Phase 5 geographic workspace

Geographic scenes, places, markers, routes, regions, and layers are stored in the existing SQLite database and owned by a project. React calls explicit Tauri commands; Rust validates command inputs and forwards authenticated requests to `/api/v1/geo`; Python services validate coordinates, GeoJSON, ownership, and linked storyboard/research records before writing. The workspace uses Leaflet and bundled Natural Earth 1:110m boundaries, with no online tile dependency.

Route editing supports ordered `[longitude, latitude]` draft points, map-click append or insertion after a selected point, a dashed live preview, point removal, and JSON editing. Layers store visibility and ordering; lock state and optional marker layer assignments persist in the database. Backend checks protect markers assigned to locked layers and prevent edits to or reordering of locked layers. Geographic scenes store camera center and zoom and can be associated with a storyboard scene from the same project. Migrations `0004`–`0008` create geographic structures and repair missing fields in older Phase 4 databases without replacing rows.

Storyboards can be written by hand as well as generated. Every storyboard still belongs to a script, which is what ties it to a project: `POST /api/v1/projects/{project_id}/storyboards` uses the requested script, otherwise the project's most recently updated one, and otherwise creates a script whose sections are all blank. It never contacts an AI provider. Storyboard updates and scene creation require a `project_id` that owns the storyboard and return 404 otherwise; the desktop also sends it when editing a scene. Migration `0009_storyboard_details` adds nullable `title` and `description` columns to `storyboards`; generated storyboards leave them empty and appear by number.

## Phase 6 video production

**Data model.** Migration `0010_video_production` adds five tables and changes no existing one: `media_assets`, `production_timelines`, `timeline_tracks`, `timeline_clips`, and `render_jobs`. All belong to a project and are deleted with it. A clip refers to a media asset, storyboard scene, geographic scene, or narration segment. If that source is deleted, the reference becomes null and the timeline reports it instead of losing the clip. Times are whole milliseconds.

**Saving.** A timeline is saved as one document with the revision it was based on; a stale revision is refused with 409. Structural faults (overlapping clips, clips on the wrong kind of track, another project's records) are rejected. Editing problems, such as a missing file or a gap before a crossfade, are saved and returned as `issues`; errors among them block rendering.

**Media storage.** Imports are probed by FFprobe, copied under a generated name to `media/projects/{id}/assets`, and given a thumbnail or waveform. The database holds only the generated name, never the original path. Allowed file formats and protocols are fixed, so a playlist or a disguised file cannot make FFmpeg open other files or the network. Removing an asset deletes only the managed copy. Rust opens the native file dialogs, and the webview loads media through the read-only `gcmedia` protocol, which accepts numeric IDs and forwards authenticated requests; local paths are not exposed to React.

**Rendering pipeline** (`services/render.py`):

1. Check FFmpeg, free disk space, and the timeline's issues, then freeze the timeline into a plan. Later edits do not affect a running render.
2. Draw maps, title cards, and subtitles as ASS files through libass. The same stills are shown in the editor.
3. Render pictures in chunks of at most eight inputs. Chunks are cut at clip edges and never inside a crossfade, which keeps memory bounded on long timelines.
4. Join the chunks without re-encoding while mixing all audio in one pass (48 kHz stereo AAC with a limiter).
5. Verify codec, size, exact frame count, duration, and that the last second decodes. Only then is the file moved to `renders` and the job marked complete.

One render runs at a time, below normal priority, on a worker thread. FFmpeg always receives an argument list, never a shell command, and user text reaches it only inside escaped ASS files. Cancelling stops FFmpeg and removes the working folder. A render that stops making progress for 300 seconds is failed. FFmpeg is tied to the backend with a Windows job object, so it cannot outlive a crash; jobs interrupted that way are marked failed at the next start.

**Transitions.** Clips on a track never overlap. A crossfade belongs to the later clip, and the earlier one is extended beneath it, holding its last video frame if necessary, so no clip moves when a transition changes.

**Two previews.** The live preview composes the real files, stills, and subtitles in the webview. It can differ slightly in subtitle wrapping, stops at 100% volume, and cannot play every codec FFmpeg can. The exact preview uses the export pipeline at 480p.

## Phase 7 advanced editing

Phase 7 extends the Phase 6 timeline, saving, and render job. None of them was replaced.

**Data model.** Migration `0011_advanced_editing` adds `effects` and `text_style` (JSON) to `timeline_clips`, `locked`, `volume`, `role`, and `duck` to `timeline_tracks`, and `chapters` to `production_timelines`. Existing rows get neutral values, so older timelines look and sound the same. A title is a clip of the new kind `text` on a visual track, so layering, fades, crossfades, hiding, and locking apply to it without special cases. Downgrading removes title clips, because Phase 6 cannot represent them.

**One set of formulas, two implementations.** The renderer (`services/effects.py`, `services/titles.py`) and the live preview (`effects.ts`, `titles.ts`) must agree. Color and ducking values are fixed in `packages/contracts/clip-effects.json`, which both test suites read.

| Effect | FFmpeg | Live preview |
| --- | --- | --- |
| Color | All controls become one 3×4 RGB matrix, applied as a `lut3d` table | The same matrix in an SVG `feColorMatrix` |
| Still size and position | `scale`, `crop`, and `overlay` | CSS transform |
| Zoom and pan | `perspective` with sub-pixel sampling on a canvas up to twice the output size, which avoids visible stepping | CSS transform |
| Crossfade | Alpha fade | Opacity |
| Dissolve | A fixed noise picture compared with a rising threshold makes the mask | Opacity equal to the average coverage, with a note |
| Titles | libass on a transparent frame | CSS using each font's own line height, which `GET /fonts` reads from Windows |
| Music lowering | A `volume` expression built from narration times | The same function on the playing element |

libass output has premultiplied, squared transparency when drawn on an empty frame. Titles are therefore drawn once on black and once on white, and the exact transparency is computed from the difference.

**Rendering.** The pipeline keeps its steps. Titles join maps and cards in step 2, effects are added to each clip's filters in step 3, and track volume and ducking to the mix in step 4. Chapters are written as MP4 metadata on final renders and checked in step 5. Color tables and filter graphs are files in the job's working folder, and user text still reaches FFmpeg only inside escaped ASS files. Long renders report which part is being rendered.

**Editor structure.** `timelineModel.ts` holds basic edits and `editModel.ts` compound ones; both are pure functions that return new content. `useEditing.ts` turns them into commands shared by the toolbar, menus, and `shortcuts.ts`. Every edit passes through `useTimeline`, which keeps undo history and saves.

**Track locks** are enforced by the model functions in the editor. The backend stores the flag but cannot tell a forbidden edit from a permitted one, because a timeline is saved as a whole document.

## Phase 8 production release

Phase 8 adds to the earlier phases and replaces none of their services. Migration `0012_ai_cameras_templates` adds the tables `generation_jobs`, `generated_files`, `camera_presets`, and `timeline_templates`, and columns for map cameras, pinned pictures, and template defaults. Existing rows keep their meaning.

### AI generation

One adapter per provider declares each model's capabilities. The interface offers exactly those, and the backend enforces them. Jobs run on an asyncio loop in one thread, with their status in SQLite. A request is sent once; only free status requests are repeated. Results pass the same FFprobe checks as imports and stay outside the media library until the user imports them. Keys are kept by Windows Credential Manager, and no route returns one. See [AI provider integration](docs/ai-provider-integration.md).

### Animated maps

A map scene can have camera keyframes. `services/camera.py` and `features/geo/camera.ts` hold the same formulas, tied together by `packages/contracts/map-camera.json`. The renderer computes each frame from its own time and draws moving maps into a lossless file, which the existing pipeline then treats like any other clip. FFmpeg draws a map on one processor core, so up to four parts are drawn at once. See [Camera keyframes](docs/CAMERA-KEYFRAMES.md).

### Templates

A template is a validated JSON document with tracks, titles, maps, chapters, and defaults, and never refers to media. Built-in templates are Python code that produces the same document as a saved one. Using a template creates ordinary maps and an ordinary timeline in one transaction.

### Packaging

```text
GeoChronicle\
  geochronicle.exe            Tauri app
  backend\                    PyInstaller folder: Python, API, migrations, borders
  ffmpeg\                     ffmpeg.exe, ffprobe.exe, license
  THIRD-PARTY-NOTICES.txt
```

`src-tauri/src/runtime.rs` decides where everything is:

| | Release build | Debug build |
| --- | --- | --- |
| Backend | `backend\geochronicle-backend.exe` beside the app | `.venv` and `run.py` in the repository |
| FFmpeg | `ffmpeg\` beside the app, never `PATH` | `PATH` or WinGet |
| Data | `GEOCHRONICLE_DATA_DIR`, else `data\` if `portable.txt` exists, else `%LOCALAPPDATA%\GeoChronicle` | The same |

- **One copy per data folder.** The app holds an exclusive lock file. A second copy brings the first one's window to the front and ends.
- **Nothing outlives the app.** The backend and its FFmpeg processes belong to a Windows job object that ends them when the app ends for any reason.
- **Startup errors have exit codes:** 21 for a damaged database, 22 for one from a newer version, and 23 if the service could not start. The app turns them into messages and offers a restore.
- **Database changes are guarded.** Before a migration the backend checks the file and makes a verified backup. Damaged and newer databases are left untouched.

The installer is Tauri's NSIS installer with a changed template (`src-tauri/windows/installer.nsi`). Tauri would install to `%LOCALAPPDATA%\GeoChronicle`, which is where projects are kept, so the default is `%LOCALAPPDATA%\Programs\GeoChronicle` and the data folder is refused. See [Building a release](docs/BUILDING-A-RELEASE.md).

### Test isolation

Under pytest, or with `GEOCHRONICLE_TEST_MODE=1`, `core/paths.py` raises an error for any database or media path inside the real application folder. Rust tests set the same variable for the backends they start.

## Phase 9 Gemini as the main AI provider

`app/ai/` holds one Gemini client and one handler for each text task. The client is the only code that sends requests to Gemini, for text as well as for pictures, video, and speech. There are no independent agents.

Text tasks run on the job manager's background loop, because the desktop shell waits at most 90 seconds for an answer. They are recorded in `ai_tasks`, since a rule on `generation_jobs` allows only media and changing it would mean rebuilding that table. A task's status and its result are saved in one transaction, so a cancelled task saves nothing.

Answers are requested with a schema and checked again on arrival. References to claims and sources are verified against the database, and a page counts as a source only if Google reports that it was read. Migration `0013_ai_engine` only adds: `ai_tasks`, `ai_usage`, `claims.uncertainty`, and `storyboard_scenes.map_plan`.

Details, limits, and what has not been tested are in [Phase 9: Gemini as the main AI provider](docs/PHASE_9_GEMINI_INTEGRATION.md).

## Phase 2 implementation (local development)

The current development build implements the Tauri 2 + React shell and a local FastAPI health service. Rust owns the spawned Python `Child`, loopback port, and per-launch random token. The port is selected by binding `127.0.0.1:0` and reading the assigned port. Windows socket-handle transfer to Uvicorn is not used: the listener is released before Python binds, so a short allocation race remains. To contain it, startup retries up to four times when the exact launched child exits before authenticated readiness; startup never treats an unauthenticated listener as the backend. Retry exhaustion moves lifecycle state to Error with a non-sensitive message.

Lifecycle state is managed by the Tauri process: Starting, Ready, Stopping, Stopped, and Error. Startup runs outside the UI event loop; one manager owns at most one child. The Settings page obtains status and invokes a retry command through Tauri IPC. Health and readiness HTTP calls carry the token only in Rust. The token is set in the child environment, required on health/readiness and the internal shutdown endpoint, and held only for the owned process lifetime. React receives status fields and safe error text, never credentials or token material.

Backend stdout and stderr are appended to `%LOCALAPPDATA%/GeoChronicle/logs/backend.log` (or a temporary-directory fallback if `LOCALAPPDATA` is unavailable). API tokens are not logged.

Normal Tauri exit sends authenticated `POST /api/v1/internal/shutdown`, waits up to five seconds for the exact child, then force-kills and waits/reaps only that `Child` if needed. Repeated shutdown is safe. A launch timeout is bounded to 20 seconds, with at most four launch attempts. Process-tree termination is intentionally not used. The lifecycle behavior and actual Python process integration are covered by Rust tests.

Backend startup configures SQLite at `%LOCALAPPDATA%/GeoChronicle/geochronicle.db` by default and applies Alembic migrations. Tests use temporary SQLite files. Migration downgrade/upgrade is covered. Packaging is described under [Phase 8](#packaging).

## Phase 3 implementation: project management

The backend owns project validation, persistence, filtering, sorting, and aggregate statistics. Alembic revision `0002_project_management` adds optional production settings (`target_duration_seconds`, `aspect_ratio`, `language`, `visual_style`), a topic index, and a valid-status constraint while retaining the integer project IDs from Phase 2. Project request/response schemas validate bounded text, language tags, aspect ratios, durations, and four lifecycle statuses. API routes require the existing per-launch authentication.

Rust provides fixed-origin typed commands for create/list/get/update/delete/statistics. A tri-state patch type distinguishes an omitted field from an explicit null for nullable values. React accesses the service only through these commands. Dashboard statistics and recent projects are loaded from SQLite; Projects supports browse, search, status filtering, sorting, pagination, details, edits, and a delete confirmation. Create Video and Media Library were added in Phase 6, and Templates in Phase 8.
