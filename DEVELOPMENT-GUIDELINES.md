# Development Guidelines

These rules apply to all phases.

## Coding standards

- Use TypeScript with strict type checking for the React application; keep UI, state, and API access responsibilities clear.
- Use idiomatic Rust and explicit Tauri capabilities. Keep native commands narrow and validate arguments at the boundary.
- Use Python 3.12, type hints, Pydantic request/response models, SQLAlchemy 2, Ruff, and structured logging in the backend.
- Prefer small cohesive modules and explicit interfaces. Keep the initial deployment a modular monolith; avoid speculative abstraction and premature service splits.
- Keep backend and frontend contracts versioned and aligned. Do not duplicate business rules across layers.
- Use replaceable adapters for each external AI capability. Keep provider-specific details inside adapters.
- Treat generated research and fact-check results as suggestions. Preserve source provenance and require explicit human review for claim verification and script section approval.
- Validate AI output against project-scoped source, claim, and script IDs before persistence. Bound provider timeouts, response sizes, retries, and stored text.
- Avoid adding dependencies unless they address a concrete need; record non-obvious architecture or dependency decisions.

## Testing and quality

- Add tests with each behavior: Pytest for backend units/integration, Vitest and React Testing Library for frontend behavior, and Rust tests for native logic where appropriate.
- Keep tests deterministic and local by default. Mock provider boundaries in tests; never send real paid API requests as part of routine test suites.
- Run relevant tests, Ruff, TypeScript checks, and builds after changes. Report commands and actual outcomes; do not infer success from a command being started.
- Add migration tests for SQLite schema changes and recovery tests for persistent jobs.

## Desktop backend lifecycle

- Rust is the sole owner of the backend child process, local port, and per-launch token. Never discover or terminate a backend by process name or PID search.
- Bind services to loopback only. The current Windows launcher releases the OS-assigned port before Python binds; therefore detect child startup collisions, retry a bounded number of times, and require authenticated readiness before marking the service Ready. Never connect to an unverified local listener.
- Keep backend authentication tokens in Rust and the child process environment. Do not pass them to React, include them in status/error payloads, or log them.
- On desktop exit, request token-authenticated shutdown, wait a bounded interval for the exact owned child, then force-terminate and reap only that child. Make shutdown idempotent.
- Model startup, readiness, shutdown, crash, error, and retry transitions explicitly. UI status must come from Tauri IPC and contain safe messages only.
- Run Alembic migrations at backend startup. Tests must use temporary data folders. A test that starts the real backend sets `GEOCHRONICLE_DATA_DIR` or `GEOCHRONICLE_DATABASE_URL`, and `GEOCHRONICLE_TEST_MODE=1`, which makes the backend refuse the real application folder. Never weaken that guard. They should include real process integration where the lifecycle crosses process boundaries.
- Never edit persisted schema outside an Alembic migration. Preserve existing Phase 2 rows and verify both migration directions on disposable test databases.
- Route project API calls through typed Tauri IPC; React must never receive the backend token or choose an arbitrary backend URL.
- Do not claim test coverage for untested paths.

## Architecture and persistence

- Keep UI presentation in React, OS integration and lifecycle in Tauri/Rust, and domain workflows/persistence/jobs in Python services.
- Keep modules replaceable behind documented interfaces while retaining one local product deployment.
- Use SQLite with Alembic migrations. Never modify a database schema outside a migration after persistence is in use.
- Keep each project's user data and generated media within dedicated project directories. Resolve paths safely and avoid writing user data into the source tree.
- Make long operations durable and observable. Use checkpoints, bounded retries, timeouts, and cleanup appropriate to each operation.
- Use FFmpeg locally for final video rendering. Invoke subprocesses with argument arrays and validate all inputs.

## Security and privacy

### Geographic visualization (Phase 5)

- Geographic records are project-scoped and must only be accessed through authenticated Rust IPC. Keep GeoJSON validation and ownership checks in the backend; React is not an authority for access control.
- The offline reference map uses Natural Earth 1:110m public-domain GeoJSON. Preserve its attribution and describe those boundaries as general reference data, not as historical or disputed borders.
- Keep route draft points ordered as `[longitude, latitude]`; map clicks must update the dashed preview, and the draft list must support selection, insertion after a point, and removal without leaving stale map layers.
- Treat SQLite databases as persistent user data. Repair historical schema drift only with forward migrations that preserve existing rows and use safe defaults for newly required values.
- Do not describe Phase 5 as complete until region editing, full resource CRUD, layer ordering and locking, storyboard association, and the native acceptance walkthrough have each been verified.

### Video production (Phases 6 and 7)

- Start FFmpeg only through `services/media.py` and `services/render.py`, with argument lists. Put user text in ASS files through `ass_text`, never in a filter string.
- Never store, log, or return a user's original file path. Delete only files inside the managed media folder.
- Draw anything that appears in both the editor and the video through `services/graphics.py`, so the two match.
- Mark a render complete only after `verify_output` has checked the file.
- Change an effect in `services/effects.py` and `effects.ts` together, and add its values to `packages/contracts/clip-effects.json`. The same applies to title layout in `services/titles.py` and `titles.ts`.
- Write timeline edits as pure functions in `timelineModel.ts` or `editModel.ts` that return the content unchanged for a locked track, and add them to the lock test.
- If the live preview can only approximate something, say so on screen.
- Keep `dragDropEnabled` off in `tauri.conf.json`: Tauri's own file-drop handling blocks dragging inside the page.
- Do not use Tauri's dialog plugin: it replaces `window.confirm` with an asynchronous version, so existing delete confirmations would no longer wait for an answer. File dialogs use `rfd` from Rust.

- Never hardcode API keys, tokens, passwords, or private certificates. Never commit `.env` files or credentials.
- Use Windows Credential Manager via keyring for provider secrets; expose only provider selection and non-secret settings to the frontend.
- Do not log credentials, authorization headers, private prompts, or sensitive user data. Redact exceptions from external providers before logging.
- Validate all user input, inter-process messages, GeoJSON, file paths, and external API responses.
- Bind the future backend to loopback only, authenticate its local client, validate origins, and expose no unnecessary local/network service.
- Keep Tauri filesystem and shell capabilities limited to the paths and operations required by the feature.
- Handle errors explicitly; return safe actionable messages to the user and preserve detailed structured diagnostics without secrets.

### AI generation, cameras, templates, and packaging (Phase 8)

- Add only endpoints and options that the provider's current reference documents, and record the page and date in `docs/ai-provider-integration.md`. Declare capabilities in the `Model` entry; do not special-case them in the interface.
- Send a request that may cost money once. Never retry it automatically.
- Say "tested" of a provider only after a real request. A passing mock test is not one.
- Change a camera formula in `services/camera.py`, `camera.ts`, and `packages/contracts/map-camera.json` together.
- Templates never refer to media files, and every built-in template must pass the same checks as an imported one.
- In Rust, wrap blocking HTTP calls made inside a command in `blocking()`. Without it, the async runtime panics.
- Installed copies use only files beside the program. Do not fall back to `PATH`, a system Python, or the repository.
- Never install into, or delete, `%LOCALAPPDATA%\GeoChronicle`.
- When Python packages change, update `requirements-release.txt` as well, and run `tests/release/acceptance.py` on the packaged copy.

## Git workflow

- Work on the specified feature branch and inspect `git status` before editing.
- Keep commits focused and separate by completed milestone when commits are authorized. Do not amend, rewrite existing commits, or push without explicit instruction.
- Never include local databases, renders, generated assets, credentials, secrets, or machine-specific IDE settings in a commit.
- Review the staged diff and run the relevant checks before each authorized commit.
