"""Program files, user data locations, and the guard that keeps tests away from real data."""
import os
import sys
from pathlib import Path

APP_FOLDER = "GeoChronicle"


class UnsafeDataPath(RuntimeError):
    """A test tried to use the user's real GeoChronicle folder."""


def is_frozen() -> bool:
    """True in the packaged backend, false when running from source."""
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Folder holding alembic.ini, the migrations, and bundled data."""
    if is_frozen():
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[2]


def world_data_file() -> Path:
    if is_frozen():
        return resource_root() / "data" / "worldCountries.json"
    # In the repository one copy serves the web view and the renderer.
    return resource_root().parents[1] / "apps" / "desktop" / "src" / "features" / "geo" / "data" / "worldCountries.json"


def default_data_dir() -> Path:
    return Path.home() / "AppData" / "Local" / APP_FOLDER


def _real_data_dirs() -> set[Path]:
    folders = {default_data_dir()}
    if os.environ.get("LOCALAPPDATA"):
        folders.add(Path(os.environ["LOCALAPPDATA"]) / APP_FOLDER)
    return {folder.resolve() for folder in folders}


def testing() -> bool:
    return "pytest" in sys.modules or os.environ.get("GEOCHRONICLE_TEST_MODE") == "1"


def guard(path: Path) -> Path:
    """Fail closed: under test, no database or media path may be inside the real application folder."""
    if testing():
        resolved = Path(path).resolve()
        if any(resolved == real or real in resolved.parents for real in _real_data_dirs()):
            raise UnsafeDataPath("Tests must use a temporary data folder. Set GEOCHRONICLE_DATA_DIR or GEOCHRONICLE_DATABASE_URL.")
    return path
