# GeoChronicle Backend

Python 3.12 FastAPI service launched and supervised by the Tauri Rust process in development. It provides authenticated project management and research/content intelligence backed by SQLite, in addition to health/readiness and migration workflows. Phase 6 adds media storage, production timelines, and FFmpeg rendering, Phase 7 adds effects, titles, track mixing, and chapters, and Phase 8 adds AI generation, map cameras, templates, and backups.

## Setup and commands

```powershell
Set-Location 'S:\Projects\GeoChronicle\services\backend'
py -3.12 -m venv .venv  # only if the repository venv does not exist
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe run.py
```

Start the Tauri desktop shell from `apps/desktop` with `npm run tauri dev`. Rust launches the exact interpreter under this `.venv`, generates a fresh per-launch token, selects an OS-assigned port, and waits for authenticated readiness. Binding is loopback-only. Windows socket activation is not used: because the selected port is released before Uvicorn binds, a collision can occur. Rust detects when its launched child exits before readiness and retries up to four times; every request must authenticate with the random token, so the app will not attach to an unrelated listener. Retry exhaustion reports an error in Settings.

The token is passed in `GEOCHRONICLE_AUTH_TOKEN` to the backend process and held by Rust. It is required by `/api/v1/health`, `/api/v1/health/ready`, all `/api/v1/projects` and `/api/v1/content` endpoints, and `POST /api/v1/internal/shutdown`; the shutdown endpoint rejects requests if no token is configured. React receives project/content data, status, and safe error text through Tauri IPC only.

Tauri exit requests authenticated shutdown and waits up to five seconds for the owned Python child. Rust then kills and reaps only that exact child if needed. Startup is bounded to 20 seconds per attempt. The Settings page exposes status refresh and retry; the retry IPC command is available only for the manager's stopped/error lifecycle.

## Database

The default database path is `%LOCALAPPDATA%\GeoChronicle\geochronicle.db`. Move everything with `GEOCHRONICLE_DATA_DIR`, or only the database with `GEOCHRONICLE_DATABASE_URL`. Startup applies Alembic migrations, after checking and backing up an existing database. Migration scripts are under `app/db/migrations`; do not change a persisted schema outside migrations. Tests use per-test temporary SQLite databases, and the backend refuses the real folder while testing.

The desktop redirects backend stdout/stderr to `%LOCALAPPDATA%\GeoChronicle\logs\backend.log` to retain startup diagnostics. The per-launch token is not written to logs.

### Project schema

`Project` retains its Phase 2 integer primary key. It stores name (required, max 200), optional topic (max 500) and description (max 5,000), status (`draft`, `in_progress`, `completed`, `archived`), optional target duration (30–7,200 seconds), aspect ratio (`16:9`, `9:16`, `1:1`, `4:3`), language tag, visual style (`hybrid`, `cinematic`, `animated_maps`), and UTC creation/update timestamps. A topic index and database status constraint support listing and integrity. Alembic revision `0002_project_management` adds the new fields with backward-compatible defaults; it does not remove existing rows.

### Research and content intelligence

Migration `0003_content_intelligence` adds research sessions, deduplicated source records and provenance, claims and source relationships, fact-check suggestions, script documents/sections/versions, storyboard scenes, and narration segments. Existing project rows remain intact. On startup, sessions left `running` by a prior process are marked failed for recovery.

Content routes below `/api/v1/content` require the same bearer authentication as project routes. They support provider status/configuration, research sessions and source details, claim review and fact-check suggestions, script versions/section editing/approval, storyboard generation, manual storyboard and scene creation, storyboard editing, and narration segmentation. An AI fact-check is stored as a suggestion; only the reviewer endpoint changes a claim's verification status. Editing/regenerating a script section revokes approval and removes narration derived from changed content. Narration planning accepts only scenes linked to approved script sections.

Google Gemini writes text by default (`GEOCHRONICLE_AI_PROVIDER=gemini`). `openai_compatible` selects another endpoint, and `none` turns AI text off. Tavily search is optional. Set these through Content Studio or `.env`. Save keys in the app under Settings, or in Windows Credential Manager from a terminal:

```powershell
keyring set GeoChronicle google
keyring set GeoChronicle tavily
keyring set GeoChronicle openai
```

`GEMINI_API_KEY` is used if no Gemini key is saved. Secrets are not stored in SQLite or sent to React. Local review, script editing, storyboard editing, and narration planning work without provider credentials. Tests use fake adapters and do not make paid external requests.

### AI tasks

| Route below `/api/v1` | Purpose |
| --- | --- |
| `GET`, `POST /projects/{id}/ai/tasks` | List tasks; start `script`, `scenes`, `analysis`, or `fact_check` |
| `GET`, `DELETE /projects/{id}/ai/tasks/{task}` | One task; remove a report |
| `POST /projects/{id}/ai/tasks/{task}/cancel` | Stop a task |
| `POST /research-sessions/{id}/cancel` | Stop research |
| `POST /projects/{id}/storyboard-scenes/{scene}/map` | Make a map from a scene's suggestion |
| `PUT /ai/text-models`, `GET /ai/usage` | The model for a task; this month's tokens |

See [Phase 9](../../docs/PHASE_9_GEMINI_INTEGRATION.md).

### Project API

All routes require the existing bearer token. List queries accept `page`, `page_size`, `search`, `status`, `sort_by` (`updated_at` or `created_at`), and `sort_order` (`asc` or `desc`). Responses include page metadata and total count.

| Method | Route | Behavior |
| --- | --- | --- |
| POST | `/api/v1/projects` | Create a draft project |
| GET | `/api/v1/projects` | Search/filter/sort/paginate projects |
| GET | `/api/v1/projects/stats` | Status totals and recently updated items |
| GET | `/api/v1/projects/{project_id}` | Project details; 404 when missing |
| PATCH | `/api/v1/projects/{project_id}` | Validate and apply partial changes |
| DELETE | `/api/v1/projects/{project_id}` | Delete one project; 204 or 404 |

The React app invokes `create_project`, `list_projects`, `get_project`, `update_project`, `delete_project`, and `get_project_stats` through Rust. Rust holds the fixed loopback URL and authorization token; the webview has no direct FastAPI access.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
Set-Location '..\..\apps\desktop\src-tauri'
cargo test
```

`cargo test` includes actual local Python process startup, authenticated readiness, missing/invalid token rejection, authenticated shutdown, process exit, and child reaping. Rust unit tests cover lifecycle decisions, serialization, project types, safe API errors, and port allocation. Frontend tests run from `apps/desktop` with `npm test` (Vitest and React Testing Library).

### Geographic visualization (Phase 5)

Authenticated `/api/v1/geo` routes provide project-scoped places, map scenes, markers, routes, regions, and ordered layers. Alembic revisions `0004_geographic_visualization` and `0005_geo_regions_and_links` add geographic entities and validated GeoJSON/research links; `0006_geo_layer_locking` persists layer locks and optional marker layer assignments; `0007_storyboard_scene_section_key` and `0008_script_section_approval` safely add two nullable/defaulted Phase 4 columns missing from older databases that were already stamped at the latest historical revision. Resource operations require the owning `project_id`; optional place, claim, source, layer, and storyboard links are checked against that project.

The desktop uses an offline Leaflet map with bundled Natural Earth 1:110m public-domain reference boundaries. It makes no tile-provider requests, so no network or tile key is required. Historical or disputed borders must be represented as explicitly labeled user GeoJSON; reference boundaries are not authoritative for those cases.

**Layer locking:** migration `0006_geo_layer_locking` adds persisted `GeoLayer.locked` (default false) and an optional marker layer reference. The backend rejects marker creation, update, or deletion on a locked layer; locked layer properties and ordering are protected until unlocked. The UI exposes lock/unlock and disables rename/delete while locked. Existing markers without a layer remain editable.

**Route editor:** start a draft with **Add route points on map**, click to append ordered `[longitude, latitude]` points, select a point, or choose **Insert after** to add the next map click between existing points. The dashed preview and numbered point list update as the draft changes; individual points can be removed before saving. The JSON editor remains available and route geometry is validated by both the desktop form and API.

**Manual storyboards:** these routes need no AI provider or credentials. Titles are trimmed and must be 1–200 characters.

| Method | Route | Behavior |
| --- | --- | --- |
| POST | `/api/v1/projects/{project_id}/storyboards` | Create an empty storyboard from `title`, optional `description`, and optional `script_id`. A project without a script gets a blank one |
| PATCH | `/api/v1/storyboards/{storyboard_id}?project_id=` | Replace the title and description |
| POST | `/api/v1/storyboards/{storyboard_id}/scenes?project_id=` | Append a scene from `title`, optional `narration_text`, `description`, and `duration_seconds` (default 20); at most 100 scenes |
| PATCH | `/api/v1/storyboard-scenes/{scene_id}?project_id=` | Edit a scene; `project_id` is optional here for compatibility, and is enforced when sent |

**Storyboard links:** `PATCH /api/v1/geo/scenes/{scene_id}?project_id=` with `{"storyboard_scene_id": 12}` associates a storyboard scene, and `{"storyboard_scene_id": null}` removes the association. A missing scene, or one from another project, returns 422 `storyboard_scene_not_found` and leaves the saved link unchanged. Migration `0009_storyboard_details` adds the nullable storyboard `title` and `description` columns.

### Video production (Phases 6 and 7)

All routes are under `/api/v1/projects/{project_id}/production`, require the launch token, and return 404 for another project's records.

| Route | Purpose |
| --- | --- |
| `GET /engine` | FFmpeg version and anything missing |
| `GET /fonts` | Installed fonts that titles can use, with their line heights |
| `GET /sources`, `GET /stills/{geo or storyboard}/{id}` | Storyboards, maps, and narration that can be used, and their pictures |
| `GET, POST /assets`, `DELETE /assets/{id}?force=` | List, import by path, or remove media. Media in use needs `force=true` |
| `GET /assets/{id}/content`, `/thumbnail`, `/cues` | File, thumbnail, and parsed SRT entries |
| `GET, POST /timelines`, `GET, PUT, DELETE /timelines/{id}` | Timelines. `PUT` replaces the whole document and needs its current `revision` |
| `POST /timelines/{id}/renders` | Start a `final` or `preview` render |
| `GET /renders`, `GET, DELETE /renders/{id}`, `POST /renders/{id}/cancel`, `GET /renders/{id}/content`, `/location` | Follow, remove, cancel, and open renders |

| Topic | Supported |
| --- | --- |
| Output | MP4, H.264 High `yuv420p`, AAC 48 kHz stereo; 720p or 1080p on the short side; 24, 25, or 30 fps; the project's aspect ratio |
| Quality | Draft (CRF 28), Standard (CRF 21), High (CRF 18, slower preset) |
| Media | 20 GB and 4 hours per file; images up to 100 megapixels |
| Timeline | 24 tracks, 500 media clips, 2,000 subtitles, 4 hours; shortest clip 0.1 seconds |
| Effects | Size 10–300%, position ±100% of the frame, one movement per clip, opacity, color, crossfade or dissolve. Visual tracks only |
| Titles | 1,000 characters, any installed TrueType font, size 12–300 relative to 1080 lines, outline or box, years from 10000 BCE to 9999 |
| Tracks | Volume 0–200%; role `standard`, `narration`, or `music`; optional lowering under narration |
| Chapters | 200 per timeline, written to final renders |
| Subtitles | SRT in UTF-8 or UTF-16. Segoe UI with Windows font fallback, including right-to-left scripts such as Urdu |

| Setting | Effect |
| --- | --- |
| `GEOCHRONICLE_MEDIA_DIR` | Media folder; the default is `media` beside the database |
| `GEOCHRONICLE_FFMPEG_DIR` | Folder containing `ffmpeg.exe` and `ffprobe.exe` |

**Errors:** messages shown to the user are plain and contain no paths. A failed render also keeps the end of FFmpeg's log as technical details, with local paths removed. A failed or cancelled render leaves the timeline, sources, and earlier videos untouched, and can be started again.

**Tests:** `test_production_api.py` covers storage, ownership, validation, and saving. `test_production_render.py` creates small clips with FFmpeg, renders them, and checks the resulting files' pixels, loudness, and frame counts. It needs FFmpeg and no network. `test_advanced_editing.py` and `test_advanced_render.py` do the same for Phase 7.

**Limits:** one subtitle style per timeline; no speed changes; one movement per clip rather than free keyframes; no curves or color wheels; videos that do not state their color space are read with FFmpeg's default; map pitch is not drawn; map layers hidden in the Geographic Workspace are left out of the video even though the workspace map still draws them.

### AI generation, cameras, templates, and backups (Phase 8)

| Route under `/api/v1` | Purpose |
| --- | --- |
| `GET /ai/providers`, `PATCH /ai/providers/{id}`, `POST /ai/providers/{id}/check`, `GET /ai/providers/{id}/voices` | Providers, models, key status, and voices |
| `PUT /ai/defaults` | Preferred model for each kind |
| `PUT, DELETE /ai/credentials/{name}` | Save or remove a key. Keys are never returned |
| `/projects/{id}/generation/jobs`, `/jobs/{id}/cancel`, `/jobs/{id}/retry` | Generation jobs |
| `/projects/{id}/generation/files/{id}/import`, `/content`, `/thumbnail`, `/location` | Results |
| `GET, POST /geo/camera/presets`, `DELETE /geo/camera/presets/{id}` | Built-in and saved camera presets |
| `POST /geo/scenes/{id}/camera/preset`, `/camera/saved/{preset}` | Keyframes for a scene, returned without saving |
| `/templates`, `/templates/{id}/duplicate`, `/file`, `/projects`, `/templates/import`, `/templates/from-timeline` | Templates |
| `POST /projects/{id}/production/timelines/from-template/{template}` | A timeline from a template |
| `GET /system/database`, `POST /system/backups` | Database health and backups |

`run.py` ends with 21 if the database is damaged, 22 if it is from a newer version, and 23 if the service could not start.

**Tests:** `test_generation.py` uses simulated provider answers and sends nothing. `test_map_camera.py`, `test_templates.py`, `test_database.py`, and `test_data_safety.py` cover the rest.

## Packaging

`geochronicle-backend.spec` packages the backend with PyInstaller, using the exact versions in `requirements-release.txt`. Run `scripts\build-release.ps1` rather than PyInstaller itself; see [Building a release](../../docs/BUILDING-A-RELEASE.md).
