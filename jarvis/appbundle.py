"""Build a minimal `Jarvis.app` bundle so macOS shows "Jarvis" (not
"python3.13") in the menu bar, Force-Quit, and the Privacy permission lists.

    python -m jarvis install-app     # create ~/Applications/Jarvis.app
    python -m jarvis uninstall-app
"""

from __future__ import annotations

import shutil
import stat
import subprocess
import sys
from pathlib import Path

import jarvis

APP_DIR = Path.home() / "Applications"
APP = APP_DIR / "Jarvis.app"
_BUNDLE_ID = "com.jarvis.app"
_REPO = Path(jarvis.__file__).resolve().parent.parent

_INFO_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Jarvis Voice</string>
  <key>CFBundleDisplayName</key><string>Jarvis Voice</string>
  <key>CFBundleIdentifier</key><string>com.jarvis.app</string>
  <key>CFBundleExecutable</key><string>JarvisLauncher</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>1.0</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSUIElement</key><true/>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSMicrophoneUsageDescription</key><string>Jarvis listens for "Hey Jarvis" and your spoken commands.</string>
</dict></plist>
"""

# CFBundleExecutable: double-clicking the app starts/restarts the managed voice
# agent (single instance via its LaunchAgent) — it does NOT spawn a duplicate
# mic owner. The LaunchAgent itself still runs Contents/MacOS/Jarvis directly.
_LAUNCHER = """#!/bin/zsh
launchctl kickstart -k "gui/$(id -u)/com.jarvis.voice" 2>/dev/null \\
  || launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.jarvis.voice.plist" 2>/dev/null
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

    # The interpreter (LaunchAgent target). PRESERVE an existing copy so its
    # code-sign hash — and the user's Microphone grant — survive a re-run.
    exe = executable_path(app)  # Contents/MacOS/Jarvis
    fresh = not exe.exists()
    if fresh:
        shutil.copy2(_gui_python(), exe)
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

    # The launcher (CFBundleExecutable) — double-click starts the voice agent.
    launcher = macos / "JarvisLauncher"
    launcher.write_text(_LAUNCHER)
    launcher.chmod(0o755)

    # Icon (waveform + mic).
    icon = _REPO / "jarvis" / "assets" / "voice_icon.icns"
    if icon.exists():
        shutil.copy2(icon, resources / "icon.icns")

    if fresh:
        codesign(app)  # sign the new binary + bundle -> TCC shows "Jarvis Voice"
    else:
        _reseal(app)   # re-seal the bundle WITHOUT re-signing the interpreter
    return app


def _reseal(app: Path) -> None:
    """Re-sign only the bundle wrapper (Info.plist changed) without --force on the
    nested interpreter, so its hash — and the mic grant keyed on it — is kept."""
    try:
        subprocess.run(
            ["codesign", "--force", "--sign", "-", "--identifier", _BUNDLE_ID,
             "--timestamp=none", str(app)],
            check=True, capture_output=True)
    except Exception:
        pass


def remove_app(dest: Path | None = None) -> None:
    app = dest or APP
    if app.exists():
        shutil.rmtree(app)
