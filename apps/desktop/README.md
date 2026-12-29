# GeoChronicle Desktop

Tauri 2 + React + TypeScript shell for the GeoChronicle Windows desktop app. It contains the dashboard, projects, Content Studio, Geographic Workspace, and the production workspace (`src/features/production/`). Data comes from the local backend through typed Rust commands. The editor's structure is described in [Architecture](../../ARCHITECTURE.md#phase-7-advanced-editing).

## Development

From this directory:

```powershell
npm install
npm run typecheck
npm run build
npm run tauri dev
```

The Rust application and native WebView require the Windows prerequisites documented in the repository root README. Tauri configuration and scoped window capabilities live in `src-tauri/`.
