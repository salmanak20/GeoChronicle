"""Collect the license texts of everything shipped with GeoChronicle.

Usage: python third_party_notices.py <repository> <packaged Python's site-packages> <output file>
"""
import json
import subprocess
import sys
from importlib import metadata
from pathlib import Path

LICENSE_NAMES = ("license", "licence", "copying", "notice")


def texts(folder: Path) -> list[str]:
    files = sorted(file for file in folder.iterdir() if file.is_file() and file.name.lower().startswith(LICENSE_NAMES)) if folder.is_dir() else []
    return [file.read_text("utf-8", "replace").strip() for file in files]


def python_packages(site: Path):
    for item in metadata.distributions(path=[str(site)]):
        name = item.metadata["Name"]
        if name.lower() in ("pip", "pyinstaller-hooks-contrib", "altgraph", "pefile", "setuptools"):
            continue  # Used to build only.
        found = [Path(item.locate_file(file)).read_text("utf-8", "replace").strip() for file in item.files or [] if Path(str(file)).name.lower().startswith(LICENSE_NAMES)]
        yield f"{name} {item.version} (Python)", item.metadata.get("License-Expression") or item.metadata.get("License") or "", found


def npm_packages(desktop: Path):
    lock = json.loads((desktop / "package-lock.json").read_text("utf-8"))
    for path, entry in lock["packages"].items():
        if path and not entry.get("dev") and not entry.get("optional") and (desktop / path).is_dir():
            yield f"{path.split('node_modules/')[-1]} {entry['version']} (npm)", entry.get("license", ""), texts(desktop / path)


def rust_packages(manifest: Path):
    command = ["cargo", "metadata", "--format-version", "1", "--locked", "--filter-platform", "x86_64-pc-windows-msvc", "--manifest-path", str(manifest)]
    data = json.loads(subprocess.run(command, capture_output=True, check=True).stdout)
    for package in data["packages"]:
        if package["source"]:
            yield f"{package['name']} {package['version']} (Rust)", package.get("license") or "", texts(Path(package["manifest_path"]).parent)


def main() -> None:
    repository, site, output = (Path(value) for value in sys.argv[1:4])
    desktop = repository / "apps" / "desktop"
    entries = sorted([*python_packages(site), *npm_packages(desktop), *rust_packages(desktop / "src-tauri" / "Cargo.toml")], key=lambda entry: entry[0].lower())
    # The same license text is printed once, below all packages that use it.
    groups: dict[str, list[str]] = {}
    for title, license_name, found in entries:
        for text in found or [f"License: {license_name or 'see the project page'}"]:
            groups.setdefault(text, []).append(f"{title}{f' - {license_name}' if license_name and len(license_name) < 80 else ''}")
    parts = [
        "GeoChronicle includes the following third-party software.",
        "FFmpeg (ffmpeg.exe, ffprobe.exe) is a separate program under the GNU General Public License version 3. Its license, version, and source code address are in the ffmpeg folder.",
        "Python is included under the PSF License: https://docs.python.org/3.12/license.html\nThe Python program loader is part of PyInstaller, whose license permits distribution with any program.",
        "Country boundaries: Natural Earth, public domain.",
    ]
    parts += ["\n".join(dict.fromkeys(titles)) + "\n\n" + text for text, titles in groups.items()]
    output.write_text(("\n\n" + "=" * 80 + "\n\n").join(parts) + "\n", "utf-8")
    print(f"{len(entries)} packages, {len(groups)} license texts")


if __name__ == "__main__":
    main()
