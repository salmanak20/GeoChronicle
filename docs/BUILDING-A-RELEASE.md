# Building a release

## Requirements

Windows 10 or 11 (x64), Node.js 26, Rust with the MSVC toolchain and Visual Studio Build Tools, Python 3.12, and an FFmpeg build with libx264, AAC, and libass. About 5 GB of free space is needed for a first build.

## Build

```powershell
.\scripts\build-release.ps1
```

It uses the FFmpeg on `PATH`; `-FfmpegDir` names another build, which must contain `bin`, `LICENSE`, and `README.txt`. `-SkipInstall` leaves out installing npm and Python packages when they are already there.

| Step | Result |
| --- | --- |
| 1. FFmpeg | Copied to `build\bundle\ffmpeg` after checking the encoders and filters it needs |
| 2. Backend | A clean Python environment from `requirements-release.txt`, then PyInstaller, in `build\bundle\backend` |
| 3. Licenses | `THIRD-PARTY-NOTICES.txt` for the Python, npm, and Rust packages |
| 4. App and installer | `npm run tauri build` with `tauri.release.conf.json` |
| 5. Release folder | `release\` with the installer, the portable archive, guides, and `SHA256SUMS.txt` |

`build\` and `release\` are ignored by Git. The first build downloads Python packages, NSIS, and the WebView2 bootstrapper.

## Check

```powershell
python tests\release\acceptance.py --app build\portable\GeoChronicle --work C:\Temp\gc-check
```

This starts the packaged backend with an empty `PATH` apart from Windows itself, so nothing installed on the computer can help it. It creates a project, renders a video, checks the file, cancels, restarts, kills the backend during a render, and tries broken databases and FFmpeg files. The work folder must be empty, and the real data folder is refused. `--full` renders at 1080p.

```powershell
.\tests\release\installer.ps1 -Setup release\GeoChronicle-1.0.0-setup.exe -Work C:\Temp\gc-installer
```

This installs, starts, and removes GeoChronicle, with all project data in the work folder. `-Newer` adds an upgrade to the given later version, and `-Database` starts from a copy of an existing database. It refuses to run where GeoChronicle is or was installed; use a virtual machine or Windows Sandbox there. The pages of the installer have to be looked at by hand.

## Changing the version

Set it in `apps/desktop/src-tauri/tauri.conf.json`, `apps/desktop/src-tauri/Cargo.toml`, `apps/desktop/package.json`, and `services/backend/pyproject.toml`. The script stops if they differ. The file names in the guides mention it as well.

## Installer

`apps/desktop/src-tauri/windows/installer.nsi` is the template of Tauri 2.12.6 with changes marked `GeoChronicle`:

- The default folder is `%LOCALAPPDATA%\Programs\GeoChronicle`, and `%LOCALAPPDATA%\GeoChronicle` is refused, because it holds the projects.
- An update replaces the `backend` and `ffmpeg` folders as a whole, so no file of an older version stays behind.
- The uninstaller's checkbox says that projects are always kept.

After updating Tauri, compare this file with the new version's template.

## Signing

Releases are not signed. With a code signing certificate, set `bundle.windows.certificateThumbprint` or `signCommand` in `tauri.release.conf.json`, and sign `geochronicle-backend.exe` before step 4.

## Privacy

Rust stores source paths in the program. The script shortens them, and stops if the path of the builder's user folder is still in it.

## Licenses

FFmpeg is a separate program under GPL version 3. Its license and readme, which names the source code, are installed with it. Whoever distributes the installer must also make that source code available.
