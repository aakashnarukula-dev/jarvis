from __future__ import annotations

import shutil
import subprocess
import threading


class TTS:
    """Local text-to-speech via the macOS `say` binary (no network).

    ``speak`` runs `say` as a child process so ``stop`` can kill it mid-sentence
    — that's how barge-in works: when a new listen starts, the daemon calls
    ``stop`` and Jarvis goes quiet immediately.
    """

    def __init__(self, voice: str | None = None) -> None:
        self.voice = voice
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()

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
            with self._lock:
                self._proc = subprocess.Popen(argv)
            rc = self._proc.wait()
            return rc == 0
        except Exception:
            return False
        finally:
            with self._lock:
                self._proc = None

    def stop(self) -> None:
        """Kill any in-progress speech (barge-in)."""
        with self._lock:
            p = self._proc
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except Exception:
                pass
