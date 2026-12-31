# QA report for version 1.0.0

Tested on December 30, 2026, on one Windows 11 Pro computer (build 26300, x64). **There was no clean virtual machine.** What that leaves open is listed under [Not tested](#not-tested).

## Summary

| Suite | Passed | Failed | Skipped | Blocked |
| --- | --- | --- | --- | --- |
| Backend, `pytest` | 241 | 0 | 0 | 0 |
| Frontend, `vitest` | 164 | 0 | 0 | 0 |
| Rust, unit and lifecycle | 50 | 0 | 0 | 0 |
| Copy installed by the final installer, `acceptance.py`, 720p | 41 | 0 | 0 | 0 |
| Portable copy, `acceptance.py --full`, 1080p | 41 | 0 | 0 | 0 |
| Installer, `installer.ps1` with an upgrade | 22 | 0 | 0 | 0 |
| AI providers with real accounts | 0 | 0 | 0 | 4 |

The 1080p run used the build before the final one, which has the same backend. The provider tests were blocked because no API keys were available. The type check, production build, `cargo fmt -- --check`, and `git diff --check` passed.

## Simulated and real

Every automated AI test uses simulated answers. They check the exact request against the published reference, and what GeoChronicle does with results, refusals, wrong keys, lost connections, and invalid files. **They do not show that a provider accepts the requests.**

FFmpeg, SQLite, the packaged backend, the installer, and the desktop window were real in the tests below.

## Workflows

| Workflow | How it was tested |
| --- | --- |
| Create a project, also from a template | Backend tests, packaged backend, packaged app |
| Import media | Backend tests, packaged backend |
| Configure an AI provider | Backend and frontend tests; keys in a simulated credential store |
| Generate an asset | Simulated provider only |
| Import the asset, add it to the narration track | Backend tests; in the packaged app with prepared results |
| Animated maps | Backend and frontend tests, packaged backend, development app |
| Titles, narration, music, timeline editing | Backend and frontend tests, packaged backend |
| Export the final video | Backend tests, packaged backend, packaged app |

## Rendering

The test project lasts 40 seconds and has two video clips, three pictures, a map with a camera preset, a map that follows a route, titles, subtitles, a lower third, narration, ducked music, transitions, effects, and four chapters. Checked with FFprobe and by decoding the result:

| Check | 720p draft | 1080p standard |
| --- | --- | --- |
| Codecs | H.264 (yuv420p), AAC | Same |
| Picture | 1280×720, 30 fps | 1920×1080, 30 fps |
| Frames | 1200 of 1200 | 1200 of 1200 |
| Length of file, picture, and sound | 40.0 s each | 40.0 s each |
| Flash and beep, both placed at 3 s | 3.0 s and 3.0 s | Same |
| Music under speech | 12 dB quieter | Same |
| Rendered preview against the video | Mean difference 0.13 of 255 | 0.09 of 255 |
| Render time | 23 s | 127 s, while the computer was also compiling |

Every frame decoded without an error, and all four chapters were in place. A sheet of frames was also looked at.

**Cancelling** stopped FFmpeg at once, left no partial file or process, and left the project unchanged. **Ending the backend by force** during a render ended FFmpeg as well, and the next start reported the interrupted render.

## Installation

The installed copy was used through its own window: create a project from a template, render, cancel, close, start again, and open the project.

| Scenario | Result |
| --- | --- |
| Installer created | Pass |
| Installation to the default folder and to a chosen folder | Pass, silent |
| App and backend start | Pass |
| Included FFmpeg found, with no FFmpeg or Python on `PATH` | Pass |
| Project created and saved | Pass |
| Video rendered | Pass |
| Restart, project opens again | Pass |
| Upgrade | Pass, to a test version 1.0.1 made from the same code |
| Older version refused after an upgrade | Pass |
| Data kept by upgrade and uninstall | Pass, with a copy of a Phase 7 database |
| Uninstall | Pass; only the last program folder stays in the registry |
| Data folder refused as program folder | Pass, tested on the installer's own check in a separate small installer |
| Portable copy | Pass |

GeoChronicle was not installed before the tests, and everything they installed was removed. All project data was in test folders. The SHA-256 of the real database was the same before and after.

## Not tested

- AI providers with real accounts.
- A computer without developer tools, Windows 10, and other user accounts.
- The pages of the installer and uninstaller. All runs were silent.
- Installing WebView2 where it is missing.
- An upgrade that changes the database between two installed versions. The change from a development build was tested.
- Storing a real key in Windows Credential Manager from the packaged app.
- Videos much longer than two minutes, and computers with little memory.

The tests ran inside the environment of a desktop app that can keep its own copy of registry entries. One normal installation by hand is therefore still advisable before publishing.

## Problems found and fixed

- AI Studio showed times in UTC as if they were local.
- The released program contained the builder's account name in source paths.
- The program, the installer, and the shortcuts had Tauri's standard icon instead of GeoChronicle's.
- `SHA256SUMS.txt` had Windows line endings, which `sha256sum -c` cannot read.
- Adjacent rows in the AI Studio form had no space between them.
- Two published advisories, in `serde_json` and `pytest`.
- In the tests themselves: the cancellation check could not see FFmpeg while it drew maps, and the installer test left a registry entry that affected the next run.

## Security

| Check | Result |
| --- | --- |
| Keys and passwords in the repository and the released files | None found |
| `.env` files, databases, or private keys tracked by Git | None |
| Keys in the frontend, logs, API responses, or database | None; covered by tests |
| `npm audit` | 0 vulnerabilities |
| Python and Rust packages against the OSV database | No known vulnerability. `chrono`, marked as unmaintained, is in the lock file but is not compiled for Windows |
| Database, media, and download paths | Restricted; covered by tests |

## Phase 9, after version 1.0.0

Tested on December 30, 2026, on the same computer. This code is not part of the 1.0.0 release.

| Suite | Passed | Failed | Blocked |
| --- | --- | --- | --- |
| Backend, `pytest` | 314 | 0 | 0 |
| Frontend, `vitest` | 180 | 0 | 0 |
| Rust, unit and lifecycle | 50 | 0 | 0 |
| Portable copy, `acceptance.py`, 720p | 43 | 0 | 0 |
| Gemini with a real account | 0 | 0 | 1 |

- **Simulated:** every answer from Gemini. The tests check the exact request, retries, cut-off and malformed answers, wrong keys, missing credit, cancellation, and that no key reaches the log, the database, or the interface.
- **Real:** the packaged app and backend, the database, FFmpeg, and the update from the 1.0.0 database.
- **Not repeated:** the installer test and the 1080p run. The installer was built but not installed.

## Version 1.1.0

Tested on December 31, 2026, on the same computer, with the files that were released.

| Suite | Passed | Failed | Blocked |
| --- | --- | --- | --- |
| Backend, `pytest` | 314 | 0 | 0 |
| Frontend, `vitest` | 180 | 0 | 0 |
| Rust, unit and lifecycle | 50 | 0 | 0 |
| Portable copy, `acceptance.py`, 720p | 43 | 0 | 0 |
| Installer, `installer.ps1`, upgrade from 1.0.0 | 22 | 0 | 0 |
| Installer, `installer.ps1`, new installation | 16 | 0 | 0 |
| Gemini with a real account | 0 | 0 | 1 |

- **Upgrade:** installed 1.0.0, started it, and installed 1.1.0 over it. The database went from `0012_ai_cameras_templates` to `0013_ai_engine`, and the backup made before it still has the old version. Both passed SQLite's integrity check. The database held no projects.
- **Failed once, then passed:** the Rust test for an occupied port, while the backend tests ran at the same time. It allows 8 seconds for a start that takes 5 to 7 alone. It passed four times in a row afterwards.
- **Not repeated:** the 1080p run. A clean computer, Windows 10, and the installer's pages are still not tested.
