from __future__ import annotations

from enum import Enum
from pathlib import Path

# jarvis/voice/hud.py -> repo root is two parents up.
_OVERLAY = (
    Path(__file__).resolve().parents[2] / "docs" / "mockups" / "voice-hud-mock.html"
)


def overlay_html_path() -> str:
    """Absolute path to the bars-waveform HUD mock the overlay renders."""
    return str(_OVERLAY)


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
        return self.state

    def set_amplitude(self, amplitude: float) -> float:
        self.amplitude = max(0.0, min(1.0, float(amplitude)))
        return self.amplitude

    def snapshot(self) -> dict:
        """What the overlay renders: state label + clamped amplitude."""
        return {
            "state": self.state.value,
            "amplitude": self.amplitude,
            "active": self.state is not HUDState.IDLE,
        }


def launch_overlay():
    """Open the HUD mock as a small always-on-top transparent window."""
    try:
        import webview  # pywebview, lazy-imported
    except ImportError as e:
        raise RuntimeError(
            "install pywebview to launch the voice HUD overlay"
        ) from e

    window = webview.create_window(
        "Jarvis",
        url=overlay_html_path(),
        width=300,
        height=80,
        frameless=True,
        on_top=True,
        transparent=True,
    )
    webview.start()
    return window
