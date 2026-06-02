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
    """Open ScreenshotX so the user can capture/edit. False if not installed."""
    app = screenshotx_app()
    try:
        if app is not None:
            subprocess.Popen(["open", str(app)])
        else:
            subprocess.Popen(["open", "-a", "ScreenshotX"])  # by name as a fallback
        return True
    except Exception:
        return False


def capture(region: bool = False) -> str | None:
    """Actually take a screenshot into ~/Desktop/ScreenshotX AND copy it to the
    clipboard (same as ScreenshotX). ``region`` = interactive drag-select, else
    full screen. Returns the saved filename, or None on failure/cancel."""
    import datetime
    d = screenshotx_dir()
    stamp = datetime.datetime.now().strftime("%Y-%m-%d at %H.%M.%S")
    name = f"Screenshot {stamp}.png"
    path = d / name
    cmd = ["screencapture", "-x"]            # -x: no shutter sound
    if region:
        cmd.append("-i")                     # interactive region selection
    cmd.append(str(path))
    try:
        proc = subprocess.run(cmd)
    except Exception:
        return None
    if proc.returncode != 0 or not path.exists():
        return None  # cancelled or failed
    # copy the PNG onto the clipboard, like ScreenshotX does
    try:
        subprocess.run(["osascript", "-e",
                        f'set the clipboard to (read (POSIX file "{path}") as «class PNGf»)'])
    except Exception:
        pass
    return name


def _list() -> list[dict]:
    """Raises PermissionError if macOS TCC blocks reading the Desktop folder."""
    d = screenshotx_dir()
    items = []
    for p in d.iterdir():  # may raise PermissionError (Desktop is TCC-protected)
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
    denied = False
    items: list[dict] = []
    try:
        items = _list()
    except PermissionError:
        denied = True  # backend lacks Desktop / Full Disk access
    except Exception:
        pass
    return {"dir": str(screenshotx_dir()), "installed": screenshotx_app() is not None,
            "items": items, "permission_denied": denied}


@router.get("/api/screenshots/file")
def screenshot_file(name: str = Query(...)):
    # guard against path traversal: only a bare filename inside the folder
    if "/" in name or "\\" in name or name in ("", ".", ".."):
        raise HTTPException(status_code=400, detail="bad name")
    p = screenshotx_dir() / name
    if not p.is_file() or p.suffix.lower() not in _EXTS:
        raise HTTPException(status_code=404, detail="not found")
    return FileResponse(str(p))


@router.post("/api/screenshots/capture")
def capture_screenshot(region: bool = Query(False)) -> dict:
    name = capture(region=region)
    return {"ok": name is not None, "name": name}


@router.post("/api/screenshots/open")
def open_screenshotx() -> dict:
    return {"ok": launch(), "installed": screenshotx_app() is not None}
