![GeoChronicle: documentary videos about history and geography, made on your computer](docs/images/banner.png)

# GeoChronicle

GeoChronicle is a Windows desktop application for making documentary videos about history and geopolitics. It covers the whole way from research and script to maps, narration, editing, and the finished MP4. Projects stay on your computer, and videos are rendered there too.

**Current status:** version 1.0.0, with the Gemini-centered AI of Phase 9 on the main branch and not yet in a release. AI providers have been tested only with simulated answers, not with real accounts. What was checked, and how, is in the [QA report](docs/QA-REPORT.md); known limitations are in the [development log](DEVELOPMENT-LOG.md).

## Download

Get the installer or the portable copy from the [latest release](https://github.com/salmanak20/GeoChronicle/releases/latest). Python and FFmpeg are included. The installer is not signed, so Windows shows a warning; [Installation](docs/INSTALLATION.md) explains how to check the file first.

## Screenshots

The pictures show version 1.0.0 with a small example project. Phase 9 has since added to Content Studio, AI Studio, and Settings.

### Dashboard

![Dashboard with project counts, recently updated projects, and quick actions](docs/images/dashboard.png)

Your projects at a glance: how many are in progress, completed, or still drafts, and which were changed last. A new project starts empty or from a template.

### Content Studio

![Content Studio with a storyboard and its first scene](docs/images/content-studio.png)

Research, analysis, fact-check, script, storyboard, and narration for one project, each on its own tab. AI can help if you add a Google Gemini key, but storyboards and scenes can also be written by hand.

### Geographic Workspace

![Map of the Silk Road with cities, a route, scenes, and layers](docs/images/geographic-workspace.png)

Maps with markers, routes, regions, and layers. The country borders are included, so maps work without an internet connection.

### Map camera

![Camera editor with preview, presets, and a table of keyframes](docs/images/map-camera.png)

The camera moves through keyframes that you set or that one of nine presets fills in. The exported video follows the same path as this preview.

### Create Video

![Video editor with preview, clip settings, and a timeline with several tracks](docs/images/create-video.png)

The editor combines maps, pictures, video, titles, subtitles, narration, and music on a timeline with chapters, and exports it as an MP4 in 720p or 1080p.

### Templates

![Eight included timeline templates](docs/images/templates.png)

Eight starting points with tracks, titles, map movements, and chapters already in place. You can save your own timelines as templates and share them as files.

### AI Studio

![AI Studio with the form for creating pictures](docs/images/ai-studio.png)

Pictures, video clips, and narration from Google Gemini, or optionally OpenAI, Runway, or ElevenLabs, with your own accounts. This needs an API key, and the provider charges for it.

### Settings

![Settings with the AI providers and their API keys](docs/images/settings.png)

API keys are kept in Windows Credential Manager and are never shown again. Backups of your projects are made and restored further down the page.

## Technology stack

- **Desktop:** Tauri 2, Rust, React, TypeScript, Vite, Tailwind CSS, Zustand
- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2, SQLite, Alembic, Pydantic, WebSockets
- **Media:** FFmpeg, FFprobe, Leaflet, GeoJSON, and replaceable adapters for AI pictures, video, and speech
- **Quality:** Pytest, Vitest, React Testing Library, Ruff, TypeScript checks

## Architecture overview

The application is a local-first modular monolith. The Tauri desktop shell owns the native window and operating-system integration. React/TypeScript provides the production interface. A separately packaged local FastAPI process owns application workflows, persistence, jobs, provider adapters, and render orchestration. The frontend/backend boundary and proposed local communication are described in [ARCHITECTURE.md](ARCHITECTURE.md).

Projects and research records stay on the user's machine. Google Gemini is the main AI provider, and other adapters are optional; secrets are read server-side from Windows Credential Manager through Python keyring and are not stored in SQLite, source files, or logs. Remote providers receive the topic and source excerpts submitted for the requested operation.

## Repository layout

```text
apps/desktop/       Tauri 2 + React desktop shell
services/backend/   Python API, application services, and packaging recipe
packages/contracts/ Shared API and data contracts
config/             Development and application configuration templates
resources/          Development resources
scripts/            Release build
tests/release/      Acceptance test for a packaged copy
docs/               Supplementary project documentation
```

The milestone documents live at the repository root. The desktop application is under `apps/desktop/`; the local API, project-management workflows, and database are under `services/backend/`.

## Development prerequisites

Environment audit performed on 2026-11-24 (Windows 11 x64):

| Tool | Detected | Result |
| --- | --- | --- |
| Windows | Windows 11 Pro, build 26300 | Present |
| PowerShell | 7.6.9 | Present |
| Git | 2.54.0.windows.1 | Present |
| Node.js / npm | 26.13.0 / 11.20.0 | Present; updated for desktop implementation |
| Rust / Cargo | 1.99.1 / 1.99.1, stable MSVC x64 toolchain | Present |
| Python | 3.12.10 (only Python installation found) | Required minor version present; update to a current 3.12 patch before backend work |
| FFmpeg / FFprobe | 9.0.2 full build | Present |
| Visual Studio Build Tools | VS 2022, MSVC 14.44.35207, Windows SDK 10.0.26100.0 | Present |
| Microsoft Edge WebView2 Runtime | 158.0.4370.33 | Present |

`python3` resolves to the Microsoft Store execution alias and does not launch an interpreter in this shell; use `python` or the `py` launcher. Node.js 26 is an LTS line, but the detected 26.2.0 is behind 26.13.0 LTS (released 2026-10-28); update to a current Node 26 patch before frontend implementation. Python 3.12.10 is the last 3.12 release with an official Windows installer. Python 3.12.16 is the current 3.12 security release and is source-only, so arrange a supported patched 3.12 runtime before backend implementation. See the [Python 3.12.16 release notes](https://www.python.org/downloads/release/python-31216/). Environment versions can change; rerun the checks when setting up another machine.

Tauri's current Windows prerequisites include the Microsoft C++ Build Tools and WebView2 Runtime. Both were found in this environment. See the [Tauri Windows prerequisites](https://v2.tauri.app/start/prerequisites/) and [Node.js release schedule](https://nodejs.org/en/about/previous-releases/).

## Initial setup

The repository workspace is `S:\Projects\GeoChronicle`. In PowerShell:

```powershell
Set-Location 'S:\Projects\GeoChronicle'
git status --short --branch
```

The desktop shell dependencies are declared in `apps/desktop/package.json` and locked in its npm lock file. From that directory, run `npm install`, `npm run typecheck`, `npm run build`, and `npm run tauri dev`. Rust dependencies are resolved from `apps/desktop/src-tauri/Cargo.toml` during Cargo checks/builds. Python dependencies are listed in `services/backend/requirements.txt`; use its repo-local `.venv`. Keep environment-specific settings in an untracked `.env` file based on `.env.example`; never put real credentials in that file.

### Checks

Run the desktop tests from `apps/desktop`: `npm test`, `npm run typecheck`, `npm run build`, and `npm audit --audit-level=low`. Run backend tests from `services/backend` with `.\.venv\Scripts\python.exe -m pytest -q`; run migration checks with `.\.venv\Scripts\alembic.exe check`. Run Rust checks from `apps/desktop/src-tauri` with `cargo fmt -- --check`, `cargo check`, and `cargo test`. A Tauri dev run requires both Node dependencies and the repository-local Python virtual environment.

Tests refuse to touch `%LOCALAPPDATA%\GeoChronicle`: under test, any database or media path inside it raises an error.

## What each phase added

GeoChronicle was built in nine phases. Each one extended the ones before it.

### Phase 1: desktop foundation

The native window is a Tauri 2 shell around a React interface, with the sidebar, the dashboard, and navigation between pages. The dashboard shows saved projects and their status. Native app development requires the Tauri Windows prerequisites listed above.

### Phase 2: backend foundation

A local FastAPI service, SQLite models, Alembic migrations, authenticated lifecycle, and project-management API are implemented under `services/backend/`. Start the native development app from `apps/desktop` with `npm run tauri dev`; Rust launches and supervises the local Python virtualenv backend. A release build starts the packaged backend beside it instead. See [backend setup](services/backend/README.md).

### Phase 3: project management

Projects persist in `%LOCALAPPDATA%\GeoChronicle\geochronicle.db`. The API supports authenticated project create/list/get/partial-update/delete and project statistics. Listing supports pagination, name/topic search, status filters, and updated/created sorting. React calls typed Tauri commands; Rust owns the backend URL and launch token.

Project fields are name (required, up to 200 characters), optional topic (500), description (5,000), target duration (30–7,200 seconds), aspect ratio, language, visual style, lifecycle status, and UTC creation/update timestamps. Status values are `draft`, `in_progress`, `completed`, and `archived`. Alembic migration `0002_project_management` adds the production settings fields and topic/status constraints/index while preserving existing project rows.

### Phase 4: research and content

Content Studio supports research sessions with deduplicated source provenance, claims linked to source evidence, reviewer-controlled claim status, AI fact-check suggestions, structured script drafts and versions, per-section edits/regeneration, storyboard scenes linked to script sections and researched IDs, and sentence-level narration planning with paragraph indexes and duration estimates. Script edits invalidate approval and dependent narration. Narration requires approved linked script sections.

Since Phase 9, Google Gemini does this work with one key. Tavily search and OpenAI-compatible JSON generation are optional adapters. Configure them in the app or `.env`, and save their keys under Settings. Without credentials, local review/editing workflows remain available. See [backend setup](services/backend/README.md). Migration `0003_content_intelligence` adds the new tables while preserving existing projects.

### Phase 5: Geographic Workspace

Geographic records are project-scoped through authenticated Rust IPC and persisted in SQLite. The Geographic Workspace uses Leaflet with bundled Natural Earth 1:110m reference boundaries, so the base map works offline without tile requests. Users can manage scenes, camera position and zoom, places, markers, routes, GeoJSON regions, ordered layers, visibility and storyboard links. Route drafts show numbered points and a live preview; map clicks append points or insert after a selected point, and points can be removed before save. Layer locks persist and are enforced in backend marker and layer operations. Migrations `0004`–`0008` add the geographic schema and safely repair missing Phase 4 columns in older databases; `0009` adds storyboard titles and descriptions. See [backend setup](services/backend/README.md) and the final native acceptance results in [development log](DEVELOPMENT-LOG.md).

#### Storyboards without AI, and linking them to maps

1. Open a project's **Content Studio → Storyboard** and choose **Create storyboard manually** (or **New storyboard** when some exist). Enter a title and, optionally, a description. If the project has no script, a blank one is added to hold the storyboard; no text is generated.
2. Under **Add a scene**, enter a title and optional narration or description. Saved scenes can be edited in place, and **Saved boards** reopens earlier storyboards.
3. In the **Geographic Workspace**, select a map scene and pick a scene under **Storyboard link**. The choice is saved immediately. **Remove association** (or **No association**) clears it. Only the current project's storyboard scenes are listed.

### Phase 6: video production

**Create Video** turns a project's media, storyboard scenes, and maps into an MP4 file. Rendering runs locally through FFmpeg.

1. Choose a project and create a timeline.
2. **Media:** import images (PNG, JPG, WebP), video (MP4, MOV, MKV, WebM and others), audio (MP3, WAV, AAC and others), and SRT subtitles. Files are copied into managed storage; originals are never changed or deleted.
3. **Storyboard** and **Maps:** add one scene, a whole storyboard in order, prepared narration, or a map. Clips point back to these records and never modify them.
4. Arrange clips on the timeline: drag to move, drag an edge to trim, or type exact values under **Clip**. Tracks can be added, renamed, hidden, muted, and removed. Edits save automatically and can be undone.
5. Set transitions (cut, crossfade, fade in, fade out), volume, audio fades, and subtitle text and style.
6. **Play** shows a live approximation of the timeline. **Exact preview** renders the next 10 seconds with the export pipeline.
7. **Export:** choose 720p or 1080p, 24, 25, or 30 fps, and a quality, then **Render video**. Progress is shown, the render can be cancelled, and a notice appears on any page when it ends.

Requirements and storage:

- Installed copies bring their own FFmpeg. In development, FFmpeg and FFprobe must be on `PATH`, installed through WinGet, or in the folder named by `GEOCHRONICLE_FFMPEG_DIR`. FFmpeg needs libx264, AAC, and libass. The app reports what is missing.
- Media and renders are stored in a `media` folder beside the database, by default `%LOCALAPPDATA%\GeoChronicle\media`. Set `GEOCHRONICLE_MEDIA_DIR` to use another drive.

A narration clip keeps its text and is silent until a recording is attached to it. The recording can be your own or made in AI Studio. Design details are in [Architecture](ARCHITECTURE.md#phase-6-video-production), routes and limits in [backend setup](services/backend/README.md), and results in the [development log](DEVELOPMENT-LOG.md).

### Phase 7: advanced editing

Existing timelines open unchanged, with these additions:

- **Timeline:** split, duplicate, reorder, close gaps, snap to a grid, lock and reorder tracks, drag material in from the panels, right-click menus, and keyboard shortcuts.
- **Effects:** zoom, pan, size, position, opacity, brightness, contrast, saturation, temperature, five color looks, and a dissolve transition.
- **Titles:** opening titles, headings, lower thirds, location and date labels, captions, and a historical timeline, in any installed font.
- **Audio:** track volumes, narration and music tracks, and music that is lowered automatically under narration.
- **Maps and structure:** labelled map sequences with blended transitions, and chapters that are written into the exported MP4.
- **Preview:** frame stepping and live preview of effects, titles, and the audio mix.

The [video editing guide](docs/VIDEO-EDITING.md) explains each of these and what the live preview can and cannot show.

### Phase 8: AI, moving maps, templates, and release

- **AI Studio** creates pictures, video, and narration with your own provider accounts and imports the results you choose. API keys are kept in Windows Credential Manager. See the [AI guide](docs/AI-CONFIGURATION.md).
- **Camera movement** in the Geographic Workspace animates maps with keyframes and nine presets. The export draws the same path as the preview. See the [map camera guide](docs/MAP-CAMERA.md).
- **Templates** start a project with tracks, titles, maps, chapters, and a style. See the [template guide](docs/TIMELINE-TEMPLATES.md).
- **Settings** shows provider status, database health, and backups.
- **Release:** `scripts\build-release.ps1` makes the installer and the portable archive. See [Building a release](docs/BUILDING-A-RELEASE.md).

### Phase 9: one Gemini key for all AI

- **One key:** Google Gemini covers research, analysis, scripts, storyboards, fact-checking, pictures, video, and narration. Tavily, OpenAI, Runway, and ElevenLabs are optional.
- **Sourced research:** Gemini reads the pages you name. Claims point back to them and stay unverified until you review them.
- **New in Content Studio:** a chronology, geopolitical analysis, a check of the whole script, script styles, and maps made from a scene's suggestion. Tasks run in the background and can be cancelled.
- **Settings:** a model for each kind of text, a connection test, and this month's token use.

See [Phase 9: Gemini as the main AI provider](docs/PHASE_9_GEMINI_INTEGRATION.md). It has not been tested with a real Gemini account.

## Documentation

For users:

- [Installation](docs/INSTALLATION.md), [upgrading](docs/UPGRADING.md), and [backup and recovery](docs/BACKUP-AND-RECOVERY.md)
- [Video editing](docs/VIDEO-EDITING.md), [map cameras](docs/MAP-CAMERA.md), [templates](docs/TIMELINE-TEMPLATES.md), and [AI](docs/AI-CONFIGURATION.md)
- [Release notes](docs/RELEASE-NOTES.md)

For developers:

- [Architecture](ARCHITECTURE.md)
- [AI provider integration](docs/ai-provider-integration.md) and [camera keyframes](docs/CAMERA-KEYFRAMES.md)
- [Building a release](docs/BUILDING-A-RELEASE.md)
- [Phase 9: Gemini integration](docs/PHASE_9_GEMINI_INTEGRATION.md) and the [audit before it](docs/PHASE_9_AI_ARCHITECTURE_AUDIT.md)
- [Phase 8 report](docs/PHASE-8-REPORT.md) and [QA report](docs/QA-REPORT.md)
- [Development guidelines](DEVELOPMENT-GUIDELINES.md)
- [Development log and environment audit](DEVELOPMENT-LOG.md)
- [Example local configuration](.env.example)
