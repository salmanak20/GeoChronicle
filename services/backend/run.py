"""Run the desktop-owned local API with graceful server shutdown.

The exit code tells the desktop app why the backend could not start, so it can explain what to do.
"""
import sys

import uvicorn

from app.core.config import settings
from app.main import app
from app.services.backup import DatabaseDamaged, DatabaseTooNew

EXIT_DATABASE_DAMAGED = 21
EXIT_DATABASE_TOO_NEW = 22
EXIT_START_FAILED = 23


def main() -> int:
    config = uvicorn.Config(app, host="127.0.0.1", port=settings.port, log_config=None, timeout_graceful_shutdown=4)
    server = uvicorn.Server(config)
    app.state.uvicorn_server = server
    try:
        server.run()
    except SystemExit:
        pass  # Uvicorn exits this way when the port is taken or startup failed.
    error = getattr(app.state, "startup_error", None)
    if isinstance(error, DatabaseDamaged):
        return EXIT_DATABASE_DAMAGED
    if isinstance(error, DatabaseTooNew):
        return EXIT_DATABASE_TOO_NEW
    return 0 if server.started else EXIT_START_FAILED


if __name__ == "__main__":
    sys.exit(main())
