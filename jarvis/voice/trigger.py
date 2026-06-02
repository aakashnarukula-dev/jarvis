"""Cross-process "start listening" trigger.

The Desktop backend (`jarvis serve`) runs in a DIFFERENT process from the
always-on voice agent. Only ONE process may own the (exclusive) mic — opening a
second stream segfaults PortAudio. So the backend never records: it bumps this
trigger file, and the voice agent (the sole mic owner) watches it and performs
the actual ``daemon.listen()``.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from jarvis import config

_PATH: Path = config.HOME / "voice_trigger"
_DICTATE: Path = config.HOME / "voice_dictate"
_DICTATE_RESULT: Path = config.HOME / "voice_dictation.json"


def request_listen() -> None:
    """Ask the running voice agent to do one mic listen (no mic opened here)."""
    try:
        _PATH.write_text(str(time.time()))
    except Exception:
        pass


def read_marker() -> float:
    """Current trigger timestamp (0.0 if never set / unreadable)."""
    try:
        return float(_PATH.read_text().strip())
    except Exception:
        return 0.0


def watch(on_listen, poll: float = 0.25, stop=None) -> None:
    """Block-poll the trigger; call ``on_listen`` once per new request. Designed
    to run in a daemon thread inside the voice agent. ``stop`` is an optional
    ``threading.Event``."""
    last = read_marker()
    while stop is None or not stop.is_set():
        time.sleep(poll)
        cur = read_marker()
        if cur > last:
            last = cur
            try:
                on_listen()
            except Exception:
                pass


# ── dictation (mic -> text only, for the GUI chat composer) ──────────────────

def request_dictate() -> float:
    """Ask the voice agent to capture+transcribe one utterance (no acting)."""
    ts = time.time()
    try:
        _DICTATE.write_text(str(ts))
    except Exception:
        pass
    return ts


def read_dictate_marker() -> float:
    try:
        return float(_DICTATE.read_text().strip())
    except Exception:
        return 0.0


def write_dictation(ts: float, text: str) -> None:
    try:
        _DICTATE_RESULT.write_text(json.dumps({"ts": ts, "text": text}))
    except Exception:
        pass


def read_dictation() -> tuple[float, str]:
    try:
        d = json.loads(_DICTATE_RESULT.read_text())
        return float(d.get("ts", 0.0)), str(d.get("text", ""))
    except Exception:
        return 0.0, ""


def watch_dictate(transcribe_once, poll: float = 0.2, stop=None) -> None:
    """Poll the dictate trigger; on each new request call ``transcribe_once()``
    (which records + transcribes and returns text) and publish the result."""
    last = read_dictate_marker()
    while stop is None or not stop.is_set():
        time.sleep(poll)
        cur = read_dictate_marker()
        if cur > last:
            last = cur
            try:
                text = transcribe_once() or ""
            except Exception:
                text = ""
            write_dictation(cur, text)
