from __future__ import annotations

import json
import os
from enum import Enum
from pathlib import Path

from jarvis import config

# jarvis/voice/hud.py -> repo root is two parents up.
_MOCKS = Path(__file__).resolve().parents[2] / "docs" / "mockups"
_OVERLAY = _MOCKS / "voice-hud-mock.html"
_LIVE_OVERLAY = _MOCKS / "voice-hud-live.html"


def overlay_html_path() -> str:
    """Absolute path to the bars-waveform HUD mock the overlay renders."""
    return str(_OVERLAY)


def live_overlay_html_path() -> str:
    """Absolute path to the live overlay that polls hud.json for daemon state."""
    return str(_LIVE_OVERLAY)


def state_path() -> Path:
    """Where the daemon publishes the current HUD snapshot for the overlay."""
    return config.HOME / "hud.json"


class HUDState(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"


class HUD:
    """Pure, testable state model driving the on-screen bars widget."""

    def __init__(self, state: HUDState = HUDState.IDLE) -> None:
        self.state = state
        self.amplitude = 0.0

    def set_state(self, state: HUDState) -> HUDState:
        self.state = HUDState(state)
        if self.state in (HUDState.IDLE, HUDState.THINKING):
            self.amplitude = 0.0
        self._publish()
        return self.state

    def set_amplitude(self, amplitude: float) -> float:
        self.amplitude = max(0.0, min(1.0, float(amplitude)))
        self._publish()
        return self.amplitude

    def snapshot(self) -> dict:
        """What the overlay renders: state label + clamped amplitude."""
        return {
            "state": self.state.value,
            "amplitude": self.amplitude,
            "active": self.state is not HUDState.IDLE,
        }

    def _publish(self) -> None:
        """Atomically write the snapshot for the overlay. Never raise."""
        try:
            path = state_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(json.dumps(self.snapshot()))
            os.replace(tmp, path)
        except Exception:
            pass


def launch_overlay():
    """Open the live HUD as a small always-on-top transparent window."""
    try:
        import webview  # pywebview, lazy-imported
    except ImportError as e:
        raise RuntimeError(
            "install pywebview to launch the voice HUD overlay"
        ) from e

    path = live_overlay_html_path()
    if not os.path.isfile(path):
        raise RuntimeError(f"live HUD overlay missing: {path}")

    window = webview.create_window(
        "Jarvis",
        url=path,
        width=300,
        height=80,
        frameless=True,
        on_top=True,
        transparent=True,
    )
    webview.start()
    return window
