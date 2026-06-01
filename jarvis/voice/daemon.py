from __future__ import annotations

from typing import Any

from jarvis.voice.hud import HUD, HUDState
from jarvis.voice.stt import STT
from jarvis.voice.tts import TTS


class VoiceDaemon:
    """Wires STT -> agent -> TTS, driving HUD state transitions.

    `agent` only needs a `run(text) -> str` method (see jarvis.agent.Agent).
    """

    def __init__(
        self,
        agent: Any,
        tts: TTS | None = None,
        stt: STT | None = None,
        hud: HUD | None = None,
    ) -> None:
        self.agent = agent
        self.tts = tts or TTS()
        self.stt = stt or STT()
        self.hud = hud or HUD()

    def handle_utterance(self, text: str) -> str:
        self.hud.set_state(HUDState.THINKING)
        reply = self.agent.run(text)
        self.hud.set_state(HUDState.SPEAKING)
        self.tts.speak(reply)
        self.hud.set_state(HUDState.IDLE)
        return reply

    def listen_once(self, wav_path: str) -> str:
        """Transcribe a recording, then handle it end-to-end."""
        self.hud.set_state(HUDState.LISTENING)
        text = self.stt.transcribe(wav_path)
        return self.handle_utterance(text)

    def menubar(self):
        """Run a macOS menu-bar app for the daemon (lazy-imports rumps)."""
        try:
            import rumps  # lazy-imported
        except ImportError as e:
            raise RuntimeError(
                "install rumps to run the Jarvis menu-bar app"
            ) from e

        daemon = self

        class _JarvisBar(rumps.App):
            def __init__(self) -> None:
                super().__init__("Jarvis", quit_button="Quit")
                self.menu = ["Listen"]

            @rumps.clicked("Listen")
            def _listen(self, _) -> None:
                daemon.hud.set_state(HUDState.LISTENING)

        app = _JarvisBar()
        app.run()
        return app
