"""
Entry point for the Tally client backend.

Wraps the original Tally Bot app (main.py) and adds the /api routes used by
the UI. If a built frontend exists in ../frontend/dist (or ./static when
packaged) it is served from the same origin, so no CORS is needed.
"""

import os
import sys
from pathlib import Path

# Resolve everything from the app folder, not the caller's working directory.
APP_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
HOME_DIR = Path(os.environ.get("TALLY_CLIENT_HOME") or APP_DIR)
HOME_DIR.mkdir(parents=True, exist_ok=True)
os.chdir(HOME_DIR)  # log file and .env lookups land here

from fastapi.staticfiles import StaticFiles  # noqa: E402

from main import app  # noqa: E402  (original Tally Bot routes, unchanged)
from local_api import router  # noqa: E402

app.include_router(router)

for candidate in (
    Path(os.environ["TALLY_CLIENT_STATIC"]) if os.environ.get("TALLY_CLIENT_STATIC") else APP_DIR / "static",
    APP_DIR.parent / "frontend" / "dist",
):
    if candidate.is_dir():
        app.mount("/", StaticFiles(directory=candidate, html=True), name="ui")
        break

PORT = int(os.getenv("TALLY_CLIENT_PORT", "8765"))

if __name__ == "__main__":
    import uvicorn

    # Bind to loopback only: this app can read the user's Tally data.
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_config=None)
