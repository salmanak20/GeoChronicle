# GeoChronicle Desktop

Tauri 2 + React + TypeScript shell for the GeoChronicle Windows desktop app. It contains the dashboard, projects, Content Studio, AI Studio (`src/features/studio/`), Geographic Workspace, the production workspace (`src/features/production/`), templates, and settings. Data comes from the local backend through typed Rust commands. The editor's structure is described in [Architecture](../../ARCHITECTURE.md#phase-7-advanced-editing).

## Development

From this directory:

```powershell
npm install
npm run typecheck
npm run build
npm run tauri dev
```

The Rust application and native WebView require the Windows prerequisites documented in the repository root README. Tauri configuration and scoped window capabilities live in `src-tauri/`. `tauri.release.conf.json` adds the packaged backend, FFmpeg, and the installer; use it through `scripts\build-release.ps1`, as described in [Building a release](../../docs/BUILDING-A-RELEASE.md).
