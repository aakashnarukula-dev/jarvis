"""Build a minimal `Jarvis Voice.app` bundle so macOS shows "Jarvis Voice"
(not "python3.13") in the menu bar, Force-Quit, and the Privacy permission lists.

    python -m jarvis install-app     # create ~/Applications/Jarvis Voice.app
    python -m jarvis uninstall-app
"""

from __future__ import annotations

import shutil
import stat
import subprocess
import sys
from pathlib import Path

import jarvis

# The voice agent lives OUTSIDE ~/Applications so the user sees a single "Jarvis"
# app (the GUI). It's a background LSUIElement agent launched by the LaunchAgent;
# macOS still lists it as "Jarvis Voice" in the Privacy panes (name, not path).
APP_DIR = Path.home() / "Library" / "Application Support" / "Jarvis"
APP = APP_DIR / "Jarvis Voice.app"
_BUNDLE_ID = "com.jarvis.app"
_REPO = Path(jarvis.__file__).resolve().parent.parent

_INFO_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Jarvis Voice</string>
  <key>CFBundleDisplayName</key><string>Jarvis Voice</string>
  <key>CFBundleIdentifier</key><string>com.jarvis.app</string>
  <key>CFBundleExecutable</key><string>Jarvis</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>1.0</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSUIElement</key><true/>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSMicrophoneUsageDescription</key><string>Jarvis Voice listens for "Hey Jarvis" and your spoken commands.</string>
</dict></plist>
"""


def _gui_python() -> Path:
    """The framework's GUI python binary. We copy THIS into the bundle so the
    running interpreter lives inside Jarvis Voice.app — that's what makes macOS
    show "Jarvis Voice" (not "python3.13") in Accessibility/Mic permissions. (rumps would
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


def codesign(app: Path | None = None) -> bool:
    """Ad-hoc re-sign the bundle + interpreter with our OWN identifier.

    The copied framework binary is signed as ``org.python.python``; macOS keys
    the Microphone permission on that code-sign identifier, so it lists Jarvis as
    "python3.13". Re-signing the executable with ``com.jarvis.app`` makes TCC show
    a single clean "Jarvis" entry (Accessibility AND Microphone). Ad-hoc (``-``);
    returns False if codesign is unavailable rather than failing the build."""
    app = app or APP
    exe = executable_path(app)
    try:
        for target in (exe, app):  # binary first, then the bundle wrapper
            subprocess.run(
                ["codesign", "--force", "--sign", "-", "--identifier", _BUNDLE_ID,
                 "--timestamp=none", str(target)],
                check=True, capture_output=True)
        return True
    except Exception:
        return False


def build_app(command: str = "voice", dest: Path | None = None) -> Path:
    app = dest or APP
    macos = app / "Contents" / "MacOS"
    resources = app / "Contents" / "Resources"
    macos.mkdir(parents=True, exist_ok=True)
    resources.mkdir(parents=True, exist_ok=True)
    (app / "Contents" / "Info.plist").write_text(_INFO_PLIST)

    # The interpreter IS the bundle's main executable (CFBundleExecutable=Jarvis)
    # and the LaunchAgent runs it directly — that's what makes macOS attribute
    # the Microphone permission to the bundle ("Jarvis Voice"), not "python3.13".
    (macos / "JarvisLauncher").unlink(missing_ok=True)  # drop stale launcher
    exe = executable_path(app)  # Contents/MacOS/Jarvis
    shutil.copy2(_gui_python(), exe)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

    icon = _REPO / "jarvis" / "assets" / "voice_icon.icns"
    if icon.exists():
        shutil.copy2(icon, resources / "icon.icns")

    codesign(app)  # force-sign binary + bundle as com.jarvis.app -> "Jarvis Voice"
    return app


def remove_app(dest: Path | None = None) -> None:
    app = dest or APP
    if app.exists():
        shutil.rmtree(app)
