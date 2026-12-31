# Development Log

## Phase 1, Milestone 1 — Repository Initialization & Environment Audit

**Date:** 2026-11-24 (Asia/Karachi)
**Status:** Complete for this milestone; no commit created.

### Work completed

- Audited the Windows and development-tool environment before editing the workspace.
- Initialized Git with the `main` branch.
- Added a cross-stack `.gitignore` for Node.js, Python, Rust/Tauri build output, IDE files, local databases/logs, temporary/generated project output, environment files, and credentials. `.env.example` remains trackable.
- Added the requested README, architecture, development-log, guidelines, and placeholder-only environment example.
- Added minimal directory scaffolding for desktop, backend, shared contracts, tests, docs, scripts, config, and resources. No application modules or runtime dependencies were added.

### Environment audit

| Area | Observed result |
| --- | --- |
| OS | Microsoft Windows 11 Pro, version 10.0.26300, build 26300, 64-bit |
| PowerShell | 7.6.9, Core |
| Git | 2.54.0.windows.1 at `C:\Program Files\Git\cmd\git.exe` |
| Node.js / npm | v26.2.0 / 11.13.0 |
| Rust / Cargo | rustc 1.99.1 / cargo 1.99.1; `stable-x86_64-pc-windows-msvc`; x86_64-pc-windows-msvc target installed |
| Python | Python 3.12.10; `py -0p` found only 3.12. `python3` maps to a Windows Store alias and did not launch Python. |
| FFmpeg / FFprobe | 9.0.2 full build, both available on PATH |
| Visual Studio | VS 2022 Build Tools found; MSVC 14.44.35207 compiler present; Windows SDK 10.0.26100.0 present |
| WebView2 | Microsoft Edge WebView2 Runtime 158.0.4370.33 found in Edge Update registry and `C:\Program Files (x86)\Microsoft\EdgeWebView\Application` |
| PATH | Git, Node.js, Cargo, Python 3.12 and its scripts, FFmpeg WinGet link, Windows system tools, Visual Studio Code, and other developer tools are represented. No environment values other than the named relevant paths/settings were copied into repository files. |

**Follow-up:** Node.js 26.2.0 is behind Node 26.13.0 LTS (released 2026-10-28); update to a current Node 26 patch before frontend implementation. Python 3.12.10 is behind Python 3.12.16, the current source-only security release; 3.12.10 was the last official 3.12 Windows installer. Arrange a supported patched Python 3.12 runtime before backend implementation. No dependency installation was performed.

### Files created

- `.gitignore` — excludes secrets, local state, generated output, and tool/build artifacts.
- `.env.example` — placeholder configuration names only; no credential values.
- `README.md` — purpose, planned stack, structure, prerequisites, and current setup steps.
- `ARCHITECTURE.md` — planned process boundaries, persistence, jobs, providers, media, and security.
- `DEVELOPMENT-GUIDELINES.md` — coding, testing, Git, and security conventions.
- `DEVELOPMENT-LOG.md` — this audit and milestone record.
- `apps/desktop/.gitkeep`, `services/backend/.gitkeep`, `packages/contracts/.gitkeep`, `docs/.gitkeep`, `tests/.gitkeep`, `scripts/.gitkeep`, `config/.gitkeep`, `resources/.gitkeep` — preserve planned directory structure without creating empty source modules.

### Commands executed

- `Get-Location`, `git status --short --branch`, `rg --files -uu` — confirmed the target path and found an empty directory with no existing Git repository or files. The initial Git status correctly reported “not a git repository”.
- `Get-CimInstance Win32_OperatingSystem`, `$PSVersionTable` — reported Windows 11 Pro build 26300 and PowerShell 7.6.9.
- `git --version`; `node --version`; `npm --version`; `rustc --version`; `cargo --version`; `rustup show active-toolchain`; `rustup target list --installed`; `python --version`; `py -0p`; `ffmpeg -version`; `ffprobe -version` — versions and availability as listed above.
- `vswhere` queries, compiler path inspection, Windows Kits registry/folder inspection, and Edge Update WebView2 registry/folder inspection — confirmed Build Tools, MSVC, SDK, and WebView2 Runtime.
- `git init -b main` — initialized the repository. No commit or push was made.

### Validation results

- Environment checks: **PASS** for commands returning installed versions and prerequisite paths; the `python3` alias is an observed non-interpreter entry, documented above.
- Git initialization: **PASS**; branch `main`; zero commits by instruction.
- `.gitignore`: validated with `git check-ignore` cases for secrets, credentials, dependencies, databases, and generated folders, and confirmed `.env.example` is not ignored.
- Repository structure and required documents: **PASS**; see the final Git status and file inventory after validation. An initial inventory assertion treated `.gitkeep` markers and `.git` metadata as unexpected because its Windows path normalization was incomplete; the corrected assertion passed.
- Automated application tests: **NOT APPLICABLE**; there is no application code, dependency manifest, or test harness in this milestone. No test results are claimed.

### Outstanding issues

- Python 3.12 patch availability remains a future backend concern; Python was not changed during Phase 1 desktop work.
- The repository has no remote and no commits; neither was requested.
- The app shell has no persistence, backend, media pipeline, or AI functionality, by scope.

### Commands not run

No packages or large dependencies were installed. No `npm install`, Python package installation, build, or application test command was run because this milestone defines no manifests or application code.




## Phase 1 — Desktop Foundation (2026-11-25)

**Status:** Complete; no commit created.

### Work completed
- Preserved the generated Tauri 2 + React + TypeScript scaffold and completed it as the GeoChronicle desktop shell.
- Added dashboard, sidebar navigation, responsive layouts, theme toggle, clearly labeled sample-only project list, and placeholder pages for all requested sections.
- Added an explicit non-persistent placeholder dialog for unavailable project actions.
- Set product name and identifier, 1280x820 default window (minimum 760x600), restrictive CSP, and core-only Tauri capability.
- Removed the unused opener plugin and its Rust initialization; no filesystem, shell, backend, or persistence permissions were added.
- Updated Node to v26.13.0 using WinGet (user-confirmed); npm reports 11.20.0.

### Dependencies and configuration
- Desktop package uses React 19, TypeScript 6, Vite 8, Tauri 2 CLI/API, and Tauri/Rust crates. No Tailwind or UI library was added; the shell uses local CSS.
- Tauri app id: `com.geochronicle.desktop`; Vite dev URL `http://localhost:1420`; frontend production output `../dist`.
- Tauri capability grants `core:default` only. CSP restricts scripts/styles to self and network connections to Tauri IPC plus local Vite dev endpoints.
- `npm install` and final `npm audit` reported 0 vulnerabilities. No Python, backend, or media dependencies were added.

### Validation
- `npm install`: **PASS**, dependencies installed; 0 vulnerabilities.
- `npm run typecheck`: **PASS**, including final post-review run.
- `npm run build`: **PASS**, Vite production bundle generated, including final post-review run.
- `cargo check`: **PASS** after correcting the generated crate/lib name reference; final post-review run also passed.
- `npm run tauri dev`: **PASS**, Vite started on port 1420 and the Rust executable opened the GeoChronicle window. Relaunch under the tightened CSP loaded the dashboard.
- Native UI inspection: **PASS**, dashboard rendered inside Tauri; Projects and Create Video navigation switched pages; New Project displayed the explicit placeholder dialog.
- `npm run tauri build -- --no-bundle`: **PASS**, release executable produced at `src-tauri/target/release/geochronicle.exe`.
- `git diff --check`: **PASS** (there are no commits, so new files remain untracked). Secret-pattern scan found no matches.
- Lint: **NOT TESTED**, no linter or lint script is configured. Automated UI tests: **NOT TESTED**, native UI was inspected manually.

### Known scope limits and Git
- No project saving, AI, backend, video/audio processing, maps, or media persistence is implemented.
- No installer bundle was generated; the release executable was built with `--no-bundle`.
- Branch remains `main`; no commit or push. All Phase 1 work remains uncommitted.
- No Phase 2 or backend functionality was started.



## Phase 2 repair status (2026-11-25)

**Status: INCOMPLETE.** Repaired the broken sidebar JSX by removing an orphaned duplicate line. Added backend settings/models/health routes, Alembic migration, and tests; corrected the Rust backend path and selected an ephemeral localhost port. The desktop dashboard now reports backend/database health via restricted Tauri commands.

Validation actually run: backend `pytest -q` — 5 passed; fresh Alembic downgrade/upgrade/check — passed; frontend typecheck/build — passed; npm audit — 0 vulnerabilities; cargo fmt/check/test — passed (0 Rust tests); native `npm run tauri dev` showed `Backend ready · DB connected`; independent local process health/auth check passed. Shutdown of the desktop dev session did not confirm graceful child shutdown; lifecycle tests, retry handling, graceful shutdown, release build, and full documentation remain outstanding. No commit/push.
- `npm run tauri build -- --no-bundle`: PASS; release executable built at `apps/desktop/src-tauri/target/release/geochronicle.exe`.

## Phase 2 finalization — 2026-11-25

Completed the local desktop/backend lifecycle foundation without beginning Phase 3. Rust now owns one managed Python child, ephemeral loopback port, per-run token, startup state, retry path, and bounded shutdown/reaping. Startup retries early child exits up to four times and only marks Ready after token-authenticated database readiness. Since Python/Uvicorn does not receive an inherited Windows listening socket here, the OS-assigned port is released before the child binds; this small race is detected by the exact child exiting and contained by bounded retries. The launcher never accepts readiness from an unauthenticated process. Existing Phase 2 databases created with SQLAlchemy `create_all` are schema-checked and stamped at the initial Alembic revision before normal upgrades, avoiding data loss or table recreation.

Backend shutdown is available only through a token-authenticated internal endpoint. Tauri exit requests graceful shutdown, waits up to five seconds, then kills and reaps only the child it spawned if the server does not exit. The token stays in Rust/backend process memory, is not sent to React, and is cleared when the child is reaped. The Settings view shows backend and DB readiness, safe startup errors, refresh, and retry. Backend logs append to `%LOCALAPPDATA%\GeoChronicle\logs\backend.log`; tokens are not written there.

Validation results: `npm install` — up to date, zero vulnerabilities; `npm run typecheck` — pass; `npm run build` — pass; `npm audit --audit-level=low` — 0 vulnerabilities; backend `python -m pytest -q` — 14 passed, 0 failed, 0 skipped; `cargo fmt -- --check` — pass; `cargo check` — pass; `cargo test` — 15 Rust unit tests + 2 Rust integration tests passed (0 failed, 0 ignored), including real Python startup, authenticated readiness, missing and invalid credentials, graceful shutdown/reaping, occupied-port rejection, and SQLite data persistence across an actual backend process restart; native `npm run tauri dev` — app rendered, backend ready, simulated owned-child exit surfaced Error, Settings retry restored Connected / DB ready, dev exit left no GeoChronicle or backend process; `npm run tauri build -- --no-bundle` — pass, release executable created. `git diff --check` and a workspace trailing-whitespace/secrets-pattern scan — pass.

Known limitations: the native release is unbundled and does not carry the Python runtime/backend; installed-app sidecar packaging is not verified. The port handoff retains a small Windows race, managed with authenticated startup checks and bounded retry. Vitest and Ruff are not configured in this repository and were not run. Pytest emits one upstream Starlette/httpx deprecation warning. No commit or push was made; branch remains `main`.

## Phase 3 — Project Management and Persistence (2026-11-25)

**Status: Complete.** Implemented project metadata and lifecycle management on top of the existing Phase 2 database, Rust-managed authenticated backend, and GeoChronicle desktop shell. No Phase 4 work was started.

### Implementation

- Added Alembic revision `0002_project_management` for project duration, aspect ratio, language, and visual style defaults, plus topic index and valid-status constraint. Existing Phase 2 integer IDs and rows remain intact. Project schemas validate bounded text, language tags, aspect ratios, duration, and draft/in-progress/completed/archived statuses. Timestamps are UTC.
- Added authenticated API routes for create, paginated list/search/filter/sort, details, partial update, safe delete, and project statistics. Existing bearer authentication is reused.
- Added typed Rust/Tauri IPC commands for project create/list/get/update/delete/stats. Rust retains the fixed backend origin and launch token; the React webview cannot call FastAPI directly. Nullable patch values distinguish omitted keys from explicit nulls.
- Added React project forms, details and list workspace, search/status/sort/page controls, delete confirmation, actual dashboard counts/recent projects, and loading/error/empty states. Create Video, Media Library, and Templates remain clearly marked placeholders.
- Added Vitest/React Testing Library project workflow tests. Updated README, architecture, development guidelines, and backend instructions.

### Dependencies

- Added desktop development dependencies: Vitest, jsdom, `@testing-library/react`, `@testing-library/user-event`, and `@testing-library/jest-dom`; added the `npm test` script and Vitest setup/configuration. No Python or Rust dependencies were added for Phase 3.

### Validation results

- `npm install`: **PASS**, up to date; 0 vulnerabilities.
- Backend `.venv\\Scripts\\python.exe -m pytest -q`: **PASS**, 35 passed, 0 failed; 1 upstream Starlette/httpx deprecation warning.
- `.venv\\Scripts\\alembic.exe check`: **PASS**, no new upgrade operations detected. Backend tests also exercised empty downgrade/upgrade, adoption of existing Phase 2 schema, and preservation of an existing project through migration `0002`.
- `npm test`: **PASS**, 6 tests passed.
- `npm run typecheck`: **PASS**.
- `npm run build`: **PASS**, production Vite bundle generated.
- `npm audit --audit-level=low`: **PASS**, 0 vulnerabilities.
- `cargo fmt -- --check`: **PASS**.
- `cargo check`: **PASS**.
- `cargo test`: **PASS**, 21 unit tests and 2 Python backend lifecycle integration tests passed; 0 failed.
- Native `npm run tauri dev`: **PASS**. Created a project, edited its topic, verified dashboard totals (1 total/1 draft), closed and relaunched with the supported Tauri dev command, verified the project remained in SQLite, deleted it through the app's confirmation dialog, and verified the project list and dashboard returned to zero.
- `npm run tauri build -- --no-bundle`: **PASS**, optimized Windows executable produced. This does not package an installer or Python sidecar.

### Scope, security, and limitations

- No AI/research/script generation, maps, asset library, audio, video timeline, FFmpeg rendering, or media generation was added.
- Tauri still uses restrictive core-only capabilities. Project requests are authenticated and fixed-origin through Rust; no token is sent to React or written to logs. The development validation project was removed after the test.
- The FastAPI runtime is not packaged with the unbundled release executable. Ruff/linting is not configured. Backend tests emit one upstream deprecation warning.
- The native project create/edit/reopen/delete path and dashboard values were manually verified in the Windows application; this is separate from the automated unit and integration suites.

### Git

- Branch: `main`. The repository had no commits and no configured remote at the start of this milestone; existing Phase 1, Phase 2, and Phase 3 files were therefore untracked together. The user subsequently instructed to push the files, superseding the attachment's initial no-push instruction. This log entry was drafted before the first commit; the final delivery records the actual commit and push outcome. No existing commit will be amended or rewritten.

## Phase 4 — Research, Scriptwriting, and Content Intelligence (2026-11-25)

**Status: Complete.** Added authenticated research sessions and source provenance, evidence-linked claims and reviewer-controlled verification, AI fact-check suggestions, structured/versioned scripts with section editing and approval, storyboards linked to scripts and researched references, and narration segmentation with paragraph indexes and duration estimates. Provider credentials remain in Windows Credential Manager. Research and AI generation adapters are optional and replaceable; external calls are bounded and outputs validated. Migration `0003_content_intelligence` preserves existing projects and supports downgrade/upgrade.

Validation: backend `.venv\Scripts\python.exe -m pytest -q` — 44 passed, one upstream deprecation warning; disposable SQLite `alembic upgrade head` and `alembic check` — passed, no new operations detected; frontend `npm test -- --reporter=dot` — 9 passed; `npm run typecheck` and `npm run build` — passed; `npm audit --audit-level=low` — 0 vulnerabilities; Rust `cargo fmt -- --check`, `cargo check`, `cargo test` — passed (23 unit tests and 2 backend lifecycle integration tests). Native Tauri dev startup showed `Backend connected · DB ready` and the empty local project workspace using a temporary database. No external provider credentials were configured, so remote research was not exercised end-to-end; adapter behavior is covered by deterministic tests.

Known limitations: no image/speech synthesis, map workspace, video timeline/rendering, or packaged Python sidecar. Real provider availability depends on user-supplied credentials and network connectivity. The development-only Python backend remains unbundled in release builds.

## Phase 5 — Geographic Visualization continuation (2026-11-26)

**Status: In progress.** Recovered the existing uncommitted geographic backend and Tauri work without changing the Phase 4 commit. Fixed layer reorder response ordering and the project-isolation test invocation. Added migration `0006_geo_layer_locking`, persisted marker layer assignments, and backend enforcement preventing marker mutations and protected layer changes while locked. The React workspace includes place CRUD, marker selection/edit/delete, route JSON and map-click point insertion with a live preview and draft point removal, GeoJSON region CRUD, layer create/rename/delete/visibility/reorder/lock, storyboard association, scene create/rename/delete, and camera persistence. Added Rust IPC commands and project-scoped query forwarding.

Validation update: backend `pytest -q` — 60 passed with one upstream Starlette deprecation warning; frontend `npm test -- --run` — 19 passed; frontend `npm run build` — passed with the existing bundle-size warning; Rust `cargo fmt -- --check`, `cargo check`, and `cargo test` — passed (30 unit and 2 backend lifecycle tests); `git diff --check` — passed. The no-bundle Tauri build is being rerun after the final UI locking change.

Native acceptance record (Windows Tauri app, 2026-11-26): backend startup and DB readiness passed; startup migrations advanced the existing database to `0008_script_section_approval` and repaired the missing Phase 4 columns without losing the temporary test project. The Geographic Workspace opened with the offline Natural Earth map and without the former context API 500. In the temporary project, scene creation/rename, place create/edit/delete, marker create/select/edit/delete, route map-click points, live preview, insertion between points, draft point removal, route save/edit/delete, and region create/edit/delete were observed. A locked marker layer rejected marker creation with “Unlock the marker layer before adding markers.” A locked layer’s visibility and reorder controls were disabled, rename/delete controls were disabled, and backend reorder returned HTTP 409 while any layer was locked. A custom layer was created, renamed, hidden, reordered, and locked. After closing and restarting the release executable, the scene, route (before its later test deletion), zoom 4.0 and panned camera, layer order/visibility, and both layer lock states were restored. The app displayed the expected locked indicators and disabled controls after restart.

Acceptance still has one native integration blocker: no storyboard scene exists in the temporary project, and Content Studio cannot create one without a saved script; its generation flow requires unconfigured AI provider credentials. Therefore storyboard association and disassociation were not exercised in the native app. Cross-project isolation passed in `test_project_isolation_across_all_resources`, but a second native project was not created. The Phase 5 native acceptance gate is incomplete, so no final Phase 5 commit or push has been made.

Cleanup: deleted only the dedicated Phase 5 acceptance project in the native Projects screen after the walkthrough; GeoChronicle now reports zero projects. The database schema repairs and all source changes remain in the workspace.

## Phase 5 Final Acceptance Closure Pass (2026-11-26)

**Status: PARTIAL (Blocked on Native Storyboard Scene Creation).**
Preserved branch `main` at HEAD `93f91c7` and the Phase 4 commit `5d50235`. Executed the final acceptance walkthrough on the Windows release binary `apps/desktop/src-tauri/target/release/geochronicle.exe`.

### Automated Regression Verification
- **Frontend test suite (`npm test -- --run`):** PASS (19 passed across 3 test suites).
- **Frontend production build (`npm run build`):** PASS (Vite production bundle generated in 306ms).
- **Backend test suite (`pytest -q`):** PASS (60 passed, 1 upstream Starlette deprecation warning).
- **Rust code formatting (`cargo fmt -- --check`):** PASS.
- **Rust typecheck (`cargo check`):** PASS.
- **Rust test suite (`cargo test`):** PASS (30 unit tests and 2 Python backend lifecycle integration tests passed).
- **Tauri release executable build (`npm run tauri build -- --no-bundle`):** PASS (compiled release binary at `apps/desktop/src-tauri/target/release/geochronicle.exe`).
- **Repository hygiene (`git diff --check`):** PASS (0 whitespace / formatting errors).

### Native Desktop Verification
Executed through the running release desktop application (`geochronicle.exe`) with WebView2 automation:
1. **Restored native acceptance environment:** Created two dedicated test projects through the application UI:
   - `Project A - Danube Corridor` (ID 1, Topic: "Danube River Geopolitics")
   - `Project B - Baltic Maritime` (ID 2, Topic: "Baltic Sea Trade Routes")
2. **Native project isolation:**
   - In Project A: Created place `Vienna Danube` (48.2082, 16.3738), marker `Vienna Marker`, route `Danube Route A` (3 points), region `Danube Persistent Region`, custom layer `Historical Borders 1815`, and geographic scene `New map scene`.
   - In Project B: Opened Geographic Workspace; verified 0 records from Project A appeared. Created Project B's own records: place `Gdansk Port B` (54.3520, 18.6466), marker `Gdansk Marker B`, route `Baltic Shipping Lane B` (2 points), region `Baltic Economic Zone B`, custom layer `Maritime Boundaries B`, and geographic scene `New map scene`.
   - Repeatedly switched between Project A and Project B; verified strict isolation with zero cross-project leakage.
   - Restarted `geochronicle.exe` and verified project isolation and layer/place/scene persistence across process lifecycle.
3. **Region rendering & lifecycle:**
   - Created valid GeoJSON polygon region `Danube Delta Region` (`{"type":"Polygon","coordinates":[[[10,10],[15,10],[15,15],[10,15],[10,10]]]}`).
   - Verified UI confirmation "Region saved." and interactive management controls (`Edit Danube Delta Region`, `Delete Danube Delta Region`).
   - Verified Leaflet map canvas rendering (width 1096, height 1054) and captured screenshot evidence (`region_rendering_initial.png`).
   - Edited region to `Danube Delta Expanded` with updated coordinates; verified UI confirmation "Region updated." and updated controls (`region_rendering_edited.png`).
   - Deleted region via UI and confirmed dialog; verified removal from DOM and map canvas (`region_rendering_deleted.png`).
4. **Geographic scene deletion:**
   - Created scene `Scene To Delete`, saved camera position, renamed to `Scene Renamed Prior To Delete` via scene name field blur.
   - Verified renamed scene in scene selector list.
   - Deleted scene via UI `Delete scene` button and confirmation dialog.
   - Verified scene was removed immediately from scene list.
   - Restarted `geochronicle.exe` and verified scene did not reappear. Database confirmed zero orphaned records.

### Blocked Verification
- **Storyboard Scene Association & Disassociation:**
  - **Limitation:** Investigated whether an existing supported manual storyboard scene creation workflow is available in the application. In both the FastAPI backend (`services/backend/app/api/routes/content.py`), Tauri IPC layer (`apps/desktop/src-tauri/src/lib.rs`), and frontend (`apps/desktop/src/features/content/ContentWorkspace.tsx`), storyboard creation is strictly tied to `POST /api/v1/scripts/{script_id}/storyboards`, which delegates to `configured_ai_provider().generate_json(...)`.
  - There is no UI button, form, or endpoint for manual storyboard or storyboard scene creation without AI provider credentials (`providers.ai_available`).
  - The Geographic Workspace Storyboard link dropdown correctly displays "No association" when no storyboard scenes exist for the project.
  - Captured UI evidence at `storyboard_ui_unsupported.png`.
  - Per instructions, direct database insertion was not used to simulate a UI workflow, and this item is marked **BLOCKED**.

### Git Handling
In accordance with prompt instructions, because the storyboard scene association item remains BLOCKED by architectural lack of manual storyboard creation in Phase 4/5, the final Phase 5 commit was not created, all work was preserved, and no commits were amended or pushed. Branch remains `main` at `93f91c7`.

## Phase 5 Storyboard Acceptance Closure (2026-12-29)

**Status: PASS — COMPLETE.** This closes the storyboard association item marked BLOCKED in the 2026-11-26 entry above. The work was done on `main`, on top of `93f91c7`.

### Findings

- Storyboards could only be created by the AI generation route, so no storyboard scene could exist without provider credentials.
- An interrupted earlier attempt had left the backend unable to start: `routes/content.py` imported a `SceneCreate` schema that did not exist. The frontend API also named two Tauri commands that did not exist.
- Removing an association had never worked. The geographic scene update listed `storyboard_scene_id` as non-nullable, so `null` was always rejected with HTTP 422. The field is now clearable.
- Edits to a storyboard scene disappeared from view when another saved storyboard was opened and then reopened, because only one of two client-side copies was updated. Both are now updated.

### Changes

- Manual storyboard creation and editing, manual scene creation, and project ownership checks on those routes; matching Tauri commands and Content Studio forms with loading, empty, error, and retry states.
- A manual storyboard uses the project's script, or adds one with blank sections if none exists. No content is generated and no AI provider is contacted.
- The Geographic Workspace groups storyboard scenes by storyboard, names the linked scene, and has a **Remove association** action.
- Migration `0009_storyboard_details` adds nullable `title` and `description` columns to `storyboards`.

### Automated checks

- Backend `pytest`: 74 passed (14 new), one upstream Starlette deprecation warning.
- Frontend `npm test`: 26 passed (7 new). `npm run typecheck` and `npm run build`: passed, with the existing bundle-size warning.
- Rust `cargo fmt -- --check` and `cargo check`: passed. `cargo test`: 31 unit tests (1 new) and 2 backend lifecycle tests passed.
- `npm run tauri build -- --no-bundle`: passed.
- Migrations: upgrade, downgrade, and re-upgrade of a copy of the existing local database kept every row. `alembic check` is clean on a new database.

### Native walkthrough

Run in the release `geochronicle.exe` by sending mouse and keyboard input to its WebView2 window. It used a copy of the local database through `GEOCHRONICLE_DATABASE_URL`, so the real database was not modified. No AI provider was configured.

1. Created a temporary project; **Generate storyboard** was disabled.
2. Created a storyboard with a title and description.
3. Added a scene, then edited the scene title and storyboard title.
4. Created a geographic scene; its picker listed only this project's storyboard scene.
5. Associated the storyboard scene.
6. Closed the window normally and restarted.
7. The association, storyboard, and scene edits were all restored.
8. Removed the association.
9. Closed and restarted again.
10. The association was still removed, and the storyboard scene still existed.
11. A second temporary project showed no storyboard and no linkable scene from the first.
12. Deleted both temporary projects in the UI; the database returned to its original row counts with no foreign-key violations.

Places, markers, routes, regions, and layers were not repeated natively in this pass; their automated tests pass and their native results are in the entries above.

### Known limitations

- Storyboards and scenes cannot be deleted or reordered individually; deleting the project removes them.
- Content Studio lists the 20 newest storyboards of the selected script, and the map picker lists up to 200 scenes per project.
- Phase 4 routes that read a script or storyboard by ID are not project-scoped at the API. The desktop only requests IDs belonging to the open project.
- Databases created with an early version of migration `0003` report nullability differences on nine Phase 4 timestamp columns under `alembic check`. This predates Phase 5 storyboard work and does not affect the new columns.

## Phase 6 — Video Production and Rendering (2026-12-29)

**Status: PASS.** Built on `main` on top of `b9d3066`. The design is in [ARCHITECTURE.md](ARCHITECTURE.md#phase-6-video-production).

### Findings

- The backend had no media, timeline, or rendering code. Create Video and Media Library were placeholders. FFmpeg 9.0.2 with libx264, AAC, and libass was already installed.
- Rust held its state lock for the whole of each backend request, so one slow request blocked every other command and the status check. Requests are now sent after the lock is released.
- Tauri's dialog plugin replaces `window.confirm` with an asynchronous version, which would have made existing delete buttons skip their confirmation. The app uses `rfd` directly instead, the only new direct dependency.

### Changes

- Migration `0010_video_production`: five new tables, no change to existing ones.
- Backend: managed media storage, timelines with revision checks, map and subtitle drawing, the FFmpeg pipeline, and 21 production routes. Deleting a project also stops its renders and removes its managed media.
- Desktop: typed commands, native file dialogs, and a read-only media protocol.
- Interface: production workspace, Media Library page, and a render notice that appears on any page.

### Automated checks

- Backend: 122 passed (48 new), run as separate groups, with the existing Starlette deprecation warning. The render tests produce real files with FFmpeg and check their pixels, loudness, and frame counts.
- Frontend `npm test`: 67 passed (41 new). Type check and production build passed, with the existing bundle-size warning.
- Rust: `cargo fmt -- --check` and `cargo check` passed; 36 unit tests (5 new) and 2 lifecycle tests passed.
- `npm run tauri build -- --no-bundle`: passed. Installers were not built.
- Migration `0010` was upgraded, downgraded, and upgraded again on a copy of the existing database with every row kept. `alembic check` is clean on a new database.

### Native walkthrough

Run in the release `geochronicle.exe` with mouse and keyboard input, on a scratch copy of the local database. The real database was unchanged.

| Step | Result |
| --- | --- |
| 1. Create a project | Pass |
| 2–4. Import an image, a video, audio, and SRT through the native file dialog | Pass |
| 5. Create a timeline | Pass |
| 6. Add visual assets | Pass |
| 7. Add a storyboard scene | Pass; it used its linked map |
| 8. Add a geographic scene | Pass |
| 9. Add audio | Pass |
| 10. Add subtitles | Pass; two imported, one in Urdu, and one added by hand |
| 11. Configure transitions | Pass; 1-second crossfade, fade out, and audio fade |
| 12–14. Save, restart, and restore | Pass |
| 15–16. Render and observe progress | Pass; another page opened normally during the render |
| 17. Output exists and plays | Pass; also saved through the native save dialog |
| 18. Expected content | Pass; see below |
| 19. Cancel a render | Pass; FFmpeg stopped, no partial file, earlier video kept |
| 20. Delete the project | Pass; managed media removed, original files kept |

FFprobe reported H.264 1280×720 at 30 fps, 420 frames, 14.0 seconds, with AAC audio. Sampled pixels matched the image, the video, and the midpoint of their crossfade, and showed the map fading out. Music was present throughout, and the video's own sound only during its clip. The Phase 5 walkthrough was then repeated on the same build and passed.

Not repeated natively, but covered by automated tests: attaching a narration recording, removing media that is in use, and recovery after a failed render or a crash. The light theme and **Show in folder** were not checked in the native app.

### Known limitations

- No speech is generated; narration is silent until a recording is attached.
- Map layers hidden in the Geographic Workspace are left out of videos, but the workspace map itself still draws them. Map bearing and pitch are not drawn.
- The live preview is an approximation; **Exact preview** uses the export pipeline.
- Media is stored beside the database, normally on `C:`. Set `GEOCHRONICLE_MEDIA_DIR` when that drive is short of space.
- One subtitle style per timeline, and SRT files must be UTF-8 or UTF-16.
- Python, the backend, and FFmpeg are not bundled with the release executable.

### Roadmap

AI image, video, and speech generation; animated map cameras; timeline templates; and packaging the backend with the app followed in [Phase 8](#phase-8--ai-generation-map-cameras-templates-and-release-2026-12-30).

## Phase 7 — Advanced Editing and Visual Effects (2026-12-29)

**Status: PASS.** Built on `main` on top of `a17e2f0`, without changing earlier commits. The design is in [ARCHITECTURE.md](ARCHITECTURE.md#phase-7-advanced-editing), and usage is in the [video editing guide](docs/VIDEO-EDITING.md).

### Findings

- The Phase 6 timeline, save format, and render job could all be extended, so nothing was rebuilt.
- FFmpeg's `zoompan` filter moves in whole pixels and visibly shakes on slow zooms. Movement uses `perspective`, which samples between pixels.
- libass returns premultiplied colors with squared transparency on an empty frame: a 50% box came out at 25%. Titles are drawn on black and on white, and their transparency is computed from the difference.
- Tauri's file-drop handling blocks HTML drag and drop in WebView2, so it is switched off for the window. Files were never imported by dropping them.
- **A test changed the local database.** `occupied_local_port_is_not_mistaken_for_the_backend` started the backend without a test database, so `cargo test` applied migration `0011` to `%LOCALAPPDATA%\GeoChronicle\geochronicle.db`. The upgrade only adds columns with neutral values, an integrity check passed, and the database held no timelines. The test now uses a temporary database, and the file's checksum was the same before and after a full run. A Phase 6 build will not open that database unless it is downgraded to `0010_video_production`.

### Changes

- Migration `0011_advanced_editing`: columns for effects, titles, track mixing, locks, and chapters.
- Backend: `effects.py`, `titles.py`, and `fonts.py`; the render plan and filter graphs extended for effects, dissolves, titles, track volume, ducking, and chapters; `GET /fonts`.
- Desktop: typed structures for the new fields and the `production_fonts` command.
- Interface: split, duplicate, reorder, close gap, grid snapping, locks, drag and drop, context menus, shortcuts, and frame stepping; Effects, Titles, Audio, and Chapters panels; map sequences and place labels.
- The trailing blank lines in `services/render.py` and `services/timeline.py` were removed.

### Automated checks

- Backend: 154 passed (32 new), run as four parallel groups, with the existing Starlette deprecation warning. The new render tests check pixels, loudness, letter positions, and chapters in real FFmpeg output.
- Frontend `npm test`: 125 passed (58 new). Type check and production build passed, with the existing bundle-size warning. `npm audit`: 0 vulnerabilities.
- Rust: `cargo fmt -- --check` and `cargo check` passed; 37 unit tests (1 new) and 2 lifecycle tests passed.
- `npm run tauri build -- --no-bundle`: passed. Installers were not built.
- Migration `0011` was upgraded, downgraded, and upgraded again; `alembic check` is clean.

### Native walkthrough

Run in the release `geochronicle.exe` with mouse and keyboard input sent to its WebView2 window, on a scratch database that the Phase 6 code had created and filled.

| Step | Result |
| --- | --- |
| Open a Phase 6 timeline | Pass; all clips, transitions, and subtitles kept |
| Split, close gap, undo, move to another track | Pass |
| Drag media to the timeline | Pass; refused on a video track, accepted on an audio track |
| Right-click menu, separate sound from picture | Pass |
| Zoom, pan, looks, dissolve | Pass |
| Five kinds of titles, a place label, and an Urdu chapter name | Pass |
| Narration and music tracks | Pass; live music level fell from 0.45 to 0.11 as narration began |
| Lock a track, then try to delete from it | Pass; nothing changed |
| Map sequence with labels | Pass; exported with grain dissolves |
| Exact preview, export, cancel | Pass; no partial files or FFmpeg process left after cancelling |
| Restart and restore | Pass |
| Light theme, other pages | Pass |

FFprobe reported H.264 1280×720 at 30 fps, 420 frames, 14.0 seconds, AAC audio, and both chapters. The music was 12 dB quieter under the narration and back to its level afterwards.

Six moments of the live preview were compared with the same frames of the export. Four were almost identical (SSIM 0.97–0.98). The fifth was inside a dissolve, where the preview shows a fade by design. The sixth was a generated video without color information, whose colors differed slightly while its layout matched.

Two problems found in the walkthrough were fixed: a new title was invisible because the playhead stood at the start of its fade, and extra title tracks all had the same name.

Not checked natively: dragging with a physical mouse, since input was sent by automation; long timelines with many effects; and projects in other aspect ratios.

### Known limitations

- The live preview shows a dissolve as a fade, stops at 100% volume, and may wrap text slightly differently.
- Videos that do not state their color space can look slightly different in the preview and the export. This was already so in Phase 6.
- Each clip has one movement from a start to an end. Splitting a clip with a smooth movement keeps its position but eases each part separately.
- Effects apply to one clip at a time, and only one clip can be selected.
- Track locks are enforced by the editor, not by the API.
- Copied effects and undo history last until the workspace is closed.
- Media files cannot be dropped from Windows Explorer; use **Import media**.
- The Phase 6 limits on speech, subtitle style, map bearing and pitch, and packaging still apply.

### Technical debt

- The effect and title formulas exist in Python and TypeScript. The shared contract covers color and ducking; title layout is tested on each side and was compared by eye and SSIM, not by an automated cross-check.
- Zoom and pan are rendered on an enlarged canvas, which is slower than a still picture.
- The frontend is one 732 kB bundle; loading the workspaces separately would shorten startup.
- `production.css` covers the whole workspace and could be split by panel.

### Roadmap

AI image, video, and speech generation; animated map cameras; timeline templates; and packaging the backend with the app followed in [Phase 8](#phase-8--ai-generation-map-cameras-templates-and-release-2026-12-30).

## Phase 8 — AI Generation, Map Cameras, Templates, and Release (2026-12-30)

**Status: PARTIAL.** Everything is built and tested, except that no AI provider was tried with a real account, because no keys were available. Built on `main` on top of `3364731`, without changing earlier commits. See the [Phase 8 report](docs/PHASE-8-REPORT.md), the [QA report](docs/QA-REPORT.md), and [ARCHITECTURE.md](ARCHITECTURE.md#phase-8-production-release).

### Findings

- Tauri installs to `%LOCALAPPDATA%\<product name>` by default, which is exactly where the projects are. The program now goes to `Programs\GeoChronicle`, and the data folder is refused.
- Tauri's uninstaller leaves the last program folder in `HKCU\Software\GeoChronicle`, and the next installation uses it again. An installer test that leaves this behind sends the next one to its old folder.
- Blocking HTTP calls inside async Tauri commands panic when their client is dropped. They now run in `block_in_place`.
- Synchronous Tauri commands freeze the window while the backend works, so all commands are async.
- OpenAI shut down its video API in September 2026, and its speech API ends in January 2027. Neither was built.
- SQLite returns times without a zone. The AI Studio showed them five hours off until the API marked them as UTC.
- Rust writes source paths into the program, and with them the builder's account name. The release script removes them.
- The icons were still the ones Tauri generates for a new project. They are now made from `icons/icon.svg`, the mark in the app's sidebar.
- FFmpeg draws ASS shapes on one thread. Drawing a moving map in up to four parts at once took 11.1 instead of 17.1 seconds for 180 frames at 1080p.

### Changes

- Migration `0012_ai_cameras_templates`: tables for generation jobs, generated files, templates, and camera presets; camera and picture columns on maps.
- Backend: `services/generation/` with adapters for OpenAI, Google, Runway, and ElevenLabs; `credentials`, `camera`, `map_render`, `templates`, `builtin_templates`, and `backup`; `core/paths` as the only place that decides where data lives.
- Desktop: `runtime.rs` finds the packaged programs, locks the data folder, and ties the backend to the app; `studio.rs` holds the new commands.
- Interface: AI Studio, Templates, and Settings pages; the camera editor in the map workspace; one light and one dark theme for all pages; pages loaded when opened.
- Release: `scripts/build-release.ps1`, the PyInstaller specification, the NSIS template, and `tests/release/`.
- Tests: the backend suite cannot reach the real library, credentials, or the internet, and fails if the real database changes.

### Automated checks

- Backend: 241 passed (87 new), with the existing Starlette deprecation warning.
- Frontend: 164 passed (39 new). Type check and production build passed.
- Rust: 47 unit tests (10 new) and 3 lifecycle tests (1 new) passed; `cargo fmt -- --check` passed.
- Packaged backend: 41 checks passed at 720p, and again at 1080p. Installer: 22 checks passed.
- `npm audit`: 0 vulnerabilities. `serde_json` and `pytest` were updated because of published advisories.

### Known limitations and technical debt

Listed in the [Phase 8 report](docs/PHASE-8-REPORT.md#limitations).

### Roadmap

- Try each AI provider with a real account, starting with one inexpensive request.
- Sign the installer.
- Install on a clean Windows 10 and Windows 11 computer.

## 2026-12-30: Phase 9, Gemini as the main AI provider

**Status: PARTIAL.** Everything is built and tested, except that nothing was tried with a real Gemini account, because no key was available. Built on `main` on top of `5e90711`, without changing earlier commits. See [Phase 9: Gemini as the main AI provider](docs/PHASE_9_GEMINI_INTEGRATION.md) and the [audit before it](docs/PHASE_9_AI_ARCHITECTURE_AUDIT.md).

### Findings

- Google's terms do not allow the results of Google Search grounding to be stored, so research cannot be built on it. Reading pages that the user names is allowed, and works with one key.
- The desktop shell waits 90 seconds for an answer. Scripts and storyboards can take longer, so they now run in the background.
- Gemini narration ends at about 11 minutes, and Phase 8 did not notice when a recording was cut off. Long text is now recorded in parts, and a cut-off answer is refused.
- `generation_jobs` has a rule that allows only media. SQLite would have to rebuild the table to change it, so text tasks have their own table.
- The release acceptance test could read the API keys saved on the computer. It now uses a separate name in the credential store and ignores `GEMINI_API_KEY`.
- Two older frontend tests failed now and then. They moved the playhead in the instant between the timeline appearing and the preview following it. The app catches up by itself; the tests now wait.

### Changes

- Backend: `app/ai/` with one Gemini client, the model list, instructions, answer checks, and task handlers; `api/routes/ai.py`. The media adapter uses the same client.
- Migration `0013_ai_engine`: tables `ai_tasks` and `ai_usage`, and two empty columns.
- Interface: Gemini first in Settings, with text models, connection test, and token use; in Content Studio, links, chronology, analysis, script check, script styles, map suggestions, and cancellation.
- Nothing was removed: OpenAI, Runway, ElevenLabs, and Tavily remain as optional providers.

### Automated checks

- Backend: 314 passed (73 new). One of them moves a filled database to version 1.0.0's schema and back, and compares every row.
- Frontend: 180 passed (16 new). Type check and production build passed.
- Rust: 47 unit tests and 3 lifecycle tests passed; `cargo fmt -- --check` passed.
- Packaged backend: 43 checks passed at 720p. The packaged app was also opened with a prepared test project, and its Settings and Content Studio pages were looked at.
- `npm audit`: 0 vulnerabilities.

### Known limitations and technical debt

- No request has reached a real provider.
- Finding sources automatically still needs Tavily.
- Claim checks and rewriting one section wait for the answer, for at most 75 seconds, and do not run in the background.
- The compatible text provider receives no schema, so its answers fail the checks more often.
- The version number is still 1.0.0, although the database has a newer revision than the 1.0.0 release files. Raise it before publishing a build of this code.
- Clippy, which is not among the project's checks, suggests eight simplifications in older Rust code.

### Roadmap

- Go through the [steps with a real account](docs/PHASE_9_GEMINI_INTEGRATION.md#10-testing-instructions).
- Then decide whether Gemini speech can take the place of ElevenLabs.

## 2026-12-31: Version 1.1.0

The first release with Phase 9. The version number was raised, and the guides and release notes were updated. No program code was changed.

- All checks passed on the released files, including an upgrade from an installed 1.0.0. Results are in the [QA report](docs/QA-REPORT.md#version-110).
- The Rust test `occupied_local_port_is_not_mistaken_for_the_backend` can fail on a busy computer, because its limit of 8 seconds is close to the normal starting time. It then also leaves its backend running, which keeps the output of `cargo test` open.
- Still open: a real Gemini account, a clean computer, and a signed installer.
