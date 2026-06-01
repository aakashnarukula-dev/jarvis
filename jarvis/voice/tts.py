from __future__ import annotations

import shutil
import subprocess


class TTS:
    """Local text-to-speech via the macOS `say` binary (no network)."""

    def __init__(self, voice: str | None = None) -> None:
        self.voice = voice

    def available(self) -> bool:
        return shutil.which("say") is not None

    def speak(self, text: str, voice: str | None = None) -> bool:
        text = (text or "").strip()
        if not text:
            return False
        argv = ["say"]
        v = voice or self.voice
        if v:
            argv += ["-v", v]
        argv.append(text)
        try:
            proc = subprocess.run(argv, capture_output=True, text=True)
            return proc.returncode == 0
        except Exception:
            return False
