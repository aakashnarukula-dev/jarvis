"""Build a minimal `Jarvis.app` bundle so macOS shows "Jarvis" (not
"python3.13") in the menu bar, Force-Quit, and the Privacy permission lists.

    python -m jarvis install-app     # create ~/Applications/Jarvis.app
    python -m jarvis uninstall-app
"""

from __future__ import annotations

import shutil
import stat
import sys
from pathlib import Path

import jarvis

APP_DIR = Path.home() / "Applications"
APP = APP_DIR / "Jarvis.app"
_REPO = Path(jarvis.__file__).resolve().parent.parent

_INFO_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Jarvis</string>
  <key>CFBundleDisplayName</key><string>Jarvis</string>
  <key>CFBundleIdentifier</key><string>com.jarvis.app</string>
  <key>CFBundleExecutable</key><string>Jarvis</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>1.0</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSUIElement</key><true/>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSMicrophoneUsageDescription</key><string>Jarvis listens for "Hey Jarvis" and your spoken commands.</string>
</dict></plist>
"""


def _gui_python() -> Path:
    """The framework's GUI python binary. We copy THIS into the bundle so the
    running interpreter lives inside Jarvis.app — that's what makes macOS show
    "Jarvis" (not "python3.13") in Accessibility/Mic permissions. (rumps would
    otherwise re-exec the framework's Python.app.)"""
    cand = Path(sys.base_prefix) / "Resources" / "Python.app" / "Contents" / "MacOS" / "Python"
    return cand if cand.exists() else Path(sys.executable).resolve()


def _site_packages() -> Path:
    v = f"python{sys.version_info.major}.{sys.version_info.minor}"
    return _REPO / ".venv" / "lib" / v / "site-packages"


def bundle_env() -> dict[str, str]:
    """Env so the in-bundle interpreter finds the stdlib + the venv packages."""
    return {"PYTHONHOME": sys.base_prefix, "PYTHONPATH": str(_site_packages())}


def executable_path(dest: Path | None = None) -> Path:
    return (dest or APP) / "Contents" / "MacOS" / "Jarvis"


def build_app(command: str = "voice", dest: Path | None = None) -> Path:
    app = dest or APP
    macos = app / "Contents" / "MacOS"
    macos.mkdir(parents=True, exist_ok=True)
    (app / "Contents" / "Info.plist").write_text(_INFO_PLIST)
    exe = executable_path(app)
    shutil.copy2(_gui_python(), exe)  # the interpreter, named "Jarvis", inside the bundle
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return app


def remove_app(dest: Path | None = None) -> None:
    app = dest or APP
    if app.exists():
        shutil.rmtree(app)
