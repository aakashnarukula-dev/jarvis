"""ScreenshotX integration: launch the user's ScreenshotX app and surface the
images it saves to ~/Desktop/ScreenshotX inside the Jarvis Desktop GUI.

The `take_screenshot` tool calls ``launch()``; the GUI's Screenshots panel reads
``/api/screenshots`` (list) and ``/api/screenshots/file`` (bytes).
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

router = APIRouter()

_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
# the ScreenshotX repo's built bundle, used if the app isn't in /Applications
_BUILT_APP = Path.home() / "Developer" / "screenshotx" / "src-tauri" / "target" / \
    "release" / "bundle" / "macos" / "ScreenshotX.app"


def screenshotx_dir() -> Path:
    """~/Desktop/ScreenshotX (ScreenshotX's own save folder), created if missing."""
    d = Path.home() / "Desktop" / "ScreenshotX"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return d


def screenshotx_app() -> Path | None:
    for p in (Path.home() / "Applications" / "ScreenshotX.app",
              Path("/Applications/ScreenshotX.app"), _BUILT_APP):
        if p.exists():
            return p
    return None


def launch() -> bool:
    """Open ScreenshotX so the user can capture. Returns False if not installed."""
    app = screenshotx_app()
    try:
        if app is not None:
            subprocess.Popen(["open", str(app)])
        else:
            subprocess.Popen(["open", "-a", "ScreenshotX"])  # by name as a fallback
        return True
    except Exception:
        return False


def _list() -> list[dict]:
    d = screenshotx_dir()
    items = []
    for p in d.iterdir():
        if p.suffix.lower() in _EXTS and p.is_file():
            try:
                st = p.stat()
                items.append({"name": p.name, "ts": st.st_mtime, "size": st.st_size})
            except Exception:
                continue
    items.sort(key=lambda x: x["ts"], reverse=True)  # newest first
    return items


@router.get("/api/screenshots")
def list_screenshots() -> dict:
    return {"dir": str(screenshotx_dir()), "installed": screenshotx_app() is not None,
            "items": _list()}


@router.get("/api/screenshots/file")
def screenshot_file(name: str = Query(...)):
    # guard against path traversal: only a bare filename inside the folder
    if "/" in name or "\\" in name or name in ("", ".", ".."):
        raise HTTPException(status_code=400, detail="bad name")
    p = screenshotx_dir() / name
    if not p.is_file() or p.suffix.lower() not in _EXTS:
        raise HTTPException(status_code=404, detail="not found")
    return FileResponse(str(p))


@router.post("/api/screenshots/open")
def open_screenshotx() -> dict:
    return {"ok": launch(), "installed": screenshotx_app() is not None}
