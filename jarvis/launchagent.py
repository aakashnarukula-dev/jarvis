"""macOS LaunchAgents so Jarvis runs at login: the voice menubar + "Hey Jarvis"
wake-word, and the self-refinement scheduler. Install/remove via the CLI:

    python -m jarvis install-agent     # write + load both, start at login
    python -m jarvis uninstall-agent   # stop + remove
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import jarvis
from jarvis.config import HOME

LA_DIR = Path.home() / "Library" / "LaunchAgents"
_REPO = Path(jarvis.__file__).resolve().parent.parent

# keepalive: True = always running; "crash" = restart only on failure (so a
# clean menubar Quit stays quit).
AGENTS = {
    "com.jarvis.schedule": {"sub": "schedule", "keepalive": True},
    "com.jarvis.voice": {"sub": "voice", "keepalive": "crash"},
}


_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def _program_args(label: str) -> list[str]:
    """The voice agent runs the interpreter INSIDE Jarvis Voice.app so macOS shows
    "Jarvis Voice" (not "python3.13") in Accessibility/Mic. Headless agents run the
    venv python directly."""
    if label == "com.jarvis.voice":
        from jarvis.appbundle import executable_path
        return [str(executable_path()), "-m", "jarvis", "voice"]
    return [sys.executable, "-m", "jarvis", AGENTS[label]["sub"]]


def _env(label: str) -> dict[str, str]:
    env = {"PATH": _PATH}
    if label == "com.jarvis.voice":
        from jarvis.appbundle import bundle_env
        env.update(bundle_env())  # PYTHONHOME + PYTHONPATH for the in-bundle interpreter
    return env


def plist(label: str, program_args: list[str], keepalive, env: dict[str, str]) -> str:
    ka = "<true/>" if keepalive is True else \
        "<dict><key>SuccessfulExit</key><false/></dict>"
    args_xml = "".join(f"<string>{a}</string>" for a in program_args)
    env_xml = "".join(f"<key>{k}</key><string>{v}</string>" for k, v in env.items())
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>{label}</string>
  <key>ProgramArguments</key><array>{args_xml}</array>
  <key>WorkingDirectory</key><string>{_REPO}</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key>{ka}
  <key>StandardOutPath</key><string>{HOME}/{label}.out.log</string>
  <key>StandardErrorPath</key><string>{HOME}/{label}.err.log</string>
  <key>EnvironmentVariables</key><dict>{env_xml}</dict>
</dict></plist>
"""


def install(label: str, dest_dir: Path | None = None) -> Path:
    dest = dest_dir or LA_DIR
    dest.mkdir(parents=True, exist_ok=True)
    spec = AGENTS[label]
    path = dest / f"{label}.plist"
    path.write_text(plist(label, _program_args(label), spec["keepalive"], _env(label)))
    return path


def load(label: str, dest_dir: Path | None = None) -> None:
    path = (dest_dir or LA_DIR) / f"{label}.plist"
    subprocess.run(["launchctl", "unload", str(path)], capture_output=True)
    subprocess.run(["launchctl", "load", str(path)], capture_output=True)


def unload(label: str, dest_dir: Path | None = None) -> None:
    path = (dest_dir or LA_DIR) / f"{label}.plist"
    subprocess.run(["launchctl", "unload", str(path)], capture_output=True)


def install_all() -> list[str]:
    from jarvis.appbundle import build_app
    build_app()  # the voice agent launches via Jarvis Voice.app (named "Jarvis Voice")
    out = []
    for label in AGENTS:
        out.append(str(install(label)))
        load(label)
    return out


def uninstall_all() -> None:
    for label in AGENTS:
        unload(label)
        path = LA_DIR / f"{label}.plist"
        if path.exists():
            path.unlink()
