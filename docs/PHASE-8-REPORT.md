# Phase 8 report

Phase 8 turned the development build into GeoChronicle 1.0.0: AI generation, moving maps, templates, and a Windows installer. This report says what was built, why, and what is missing. Test results are in the [QA report](QA-REPORT.md).

## Status

| Part | Status |
| --- | --- |
| AI pictures, video, and speech | **Partial.** Built and tested against simulated providers. Not tested with real accounts, because no API keys were available |
| Provider settings and keys | Complete, with the same limit: a real key was never checked |
| Map cameras, keyframes, nine presets | Complete |
| Eight templates, own templates, import and export | Complete |
| Packaged backend, FFmpeg, installer, portable copy | Complete, unsigned. Tested on the development computer only |
| Backups, migration safety, test isolation | Complete |

## What was there before

Phases 1–7 already had projects, research and scripts, storyboards, the Leaflet map workspace, the timeline editor, and the FFmpeg renderer. All of it was kept. Missing were media generation, camera movement, templates, and any way to run GeoChronicle without a Python environment and an FFmpeg on `PATH`.

Inspection also found problems that a release could not keep:

- Commands blocked the window while the backend worked, and a backend could outlive a crashed app.
- The program folder and the data folder would have been the same with Tauri's default installer.
- Tests could reach the real database if they were misconfigured.
- The database was migrated without a backup or an integrity check.

## AI generation

Four providers, called only by the backend, with models taken from each provider's published reference:

| Provider | Pictures | Video | Speech |
| --- | --- | --- | --- |
| OpenAI | GPT Image 2.6 Flare, Sunburst | – | – |
| Google Gemini | Nano Banana 3, Nano Banana 2 Lite | Gemini Omni 1.2 Flash | Gemini 3.8 Flash TTS, Flash-Lite TTS |
| Runway | – | Gen-4.5, Veo 3.1, Veo 3.1 Fast | – |
| ElevenLabs | – | – | Multilingual v2, Eleven v4, Flash v2.5 |

Jobs are saved, can be cancelled and retried, and survive a restart where the provider keeps results. A request that may have been billed is never repeated automatically. Every result passes the same FFprobe checks as an imported file. The form offers only what a model documents. Details: [AI provider integration](ai-provider-integration.md).

Keys are stored in Windows Credential Manager. They never reach the database, the log, an API response, or the frontend bundle.

## Maps

A map can hold up to 50 camera keyframes with position, zoom, bearing, timing, and easing, and pictures pinned to places. Preview and renderer calculate the path separately, in TypeScript and Python, and share one contract, `packages/contracts/map-camera.json`, which tests on both sides check. Details: [camera guide](MAP-CAMERA.md) and [keyframes](CAMERA-KEYFRAMES.md).

## Templates

Templates become ordinary timelines and maps. They contain no placeholder media; the places for footage are empty. Details: [template guide](TIMELINE-TEMPLATES.md).

## Production release

- **Backend:** PyInstaller, as a folder rather than a single file, which starts faster and leaves nothing in the temporary folder.
- **FFmpeg:** the installed files, with their license. Nothing is looked up on `PATH` in a release.
- **Rust:** finds the backend, FFmpeg, and data folder, allows one app per data folder, and ends the backend and FFmpeg with the app through a Windows job object, also after a crash.
- **Installer:** NSIS through Tauri, for the current user, with a customized template. The program goes to `%LOCALAPPDATA%\Programs\GeoChronicle`; projects stay in `%LOCALAPPDATA%\GeoChronicle`, which the installer refuses as a program folder.
- **Portable copy:** the same files with `portable.txt`, which keeps data beside the program.

NSIS was chosen over MSI because Tauri supports it directly, it needs no administrator rights, and one format is enough.

## Database

Migration `0012_ai_cameras_templates` adds four tables and the camera columns. Before any migration the database is checked, and a verified backup is made. A damaged or newer database is left untouched and explained. Settings can make and restore backups. Details: [backup and recovery](BACKUP-AND-RECOVERY.md).

## Performance

Only measured problems were changed:

| Change | Before | After |
| --- | --- | --- |
| Moving maps drawn in parallel parts, 180 frames at 1080p | 17.1 s | 11.1 s, with identical frames |
| Workspaces loaded when opened; largest script file | 732 kB | 260 kB |

The Rust side also reuses one HTTP connection, and no longer blocks the window while waiting.

## Interface

Every page works in the light and dark theme. Small text is larger, keyboard focus is visible, and dialogs, errors, and progress behave alike everywhere. Settings now covers providers, backups, the data folder, and the log.

## Dependencies

- **Added, Rust:** `tokio` and `windows-sys` as direct dependencies; both were already in the dependency tree.
- **Removed, Python:** `cryptography`, which was unused, and a duplicate `httpx` line.
- **Updated:** `serde_json` to 1.0.157 and `pytest` to version 9, both because of published advisories.
- **Build only:** PyInstaller, NSIS, and the WebView2 bootstrapper.

## Limitations

- AI providers are untested with real accounts, and prices are not shown.
- The installer is not signed, so Windows warns about it.
- Maps are flat, and borders are simplified to 1:110 million.
- There is no automatic update.
- Export stops at 1080p and 30 frames per second.
- FFmpeg makes up about nine tenths of the installed size, because the full build is used.

## Technical debt

- The camera formulas exist twice, as the effect formulas do. The contract tests keep them equal.
- `lib.rs` and `production.css` are long and could be split.
- The customized installer template must be compared with Tauri's after each Tauri update.
- `pitch` is stored but not drawn.
- There is no continuous integration; the release checks are started by hand.
