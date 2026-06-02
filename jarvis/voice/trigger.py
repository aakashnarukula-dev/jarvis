"""Cross-process "start listening" trigger.

The Desktop backend (`jarvis serve`) runs in a DIFFERENT process from the
always-on voice agent. Only ONE process may own the (exclusive) mic — opening a
second stream segfaults PortAudio. So the backend never records: it bumps this
trigger file, and the voice agent (the sole mic owner) watches it and performs
the actual ``daemon.listen()``.
"""

from __future__ import annotations

import time
from pathlib import Path

from jarvis import config

_PATH: Path = config.HOME / "voice_trigger"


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
