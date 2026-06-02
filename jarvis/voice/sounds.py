"""Voice UI sound cues. Plays bundled audio non-blocking via macOS `afplay`."""

from __future__ import annotations

import subprocess
from pathlib import Path

import jarvis

_ASSETS = Path(jarvis.__file__).resolve().parent / "assets"
_WAKE = _ASSETS / "wake_sound.mp3"


def play_wake() -> None:
    """Futuristic 'I'm listening' cue — played the moment Jarvis wakes / starts
    capturing your speech (wake word, speech onset, or pill click). Non-blocking;
    silently no-ops if the file or afplay is missing."""
    try:
        if _WAKE.exists():
            subprocess.Popen(["afplay", str(_WAKE)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass
