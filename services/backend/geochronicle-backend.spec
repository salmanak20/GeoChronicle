# PyInstaller: the local API as a folder with its own Python. Built by scripts/build-release.ps1.
from pathlib import Path

root = Path(SPECPATH)
repository = root.parents[1]

analysis = Analysis(
    [str(root / "run.py")],
    pathex=[str(root)],
    datas=[
        (str(root / "alembic.ini"), "."),
        (str(root / "app" / "db" / "migrations" / "env.py"), "app/db/migrations"),
        (str(root / "app" / "db" / "migrations" / "versions" / "*.py"), "app/db/migrations/versions"),
        (str(repository / "apps" / "desktop" / "src" / "features" / "geo" / "data" / "worldCountries.json"), "data"),
    ],
    # Migrations are read from files, so PyInstaller does not see what they import.
    hiddenimports=["logging.config", "sqlalchemy.dialects.sqlite", "keyring.backends.Windows"],
    excludes=["tkinter", "pytest", "_pytest", "unittest", "pydoc", "idlelib"],
)
program = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name="geochronicle-backend",
    icon=str(repository / "apps" / "desktop" / "src-tauri" / "icons" / "icon.ico"),
    # The desktop app starts it without a window and sends its output to the log.
    console=True,
    upx=False,
)
COLLECT(program, analysis.binaries, analysis.datas, name="backend", upx=False)
