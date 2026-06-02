from __future__ import annotations

import threading
from typing import Any

from jarvis.voice.hud import HUD, HUDState
from jarvis.voice.stt import STT
from jarvis.voice.tts import TTS


class VoiceDaemon:
    """Wires mic -> STT -> agent -> TTS, driving HUD state transitions.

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
        """Transcribe a wav recording, then handle it end-to-end."""
        self.hud.set_state(HUDState.LISTENING)
        text = self.stt.transcribe(wav_path)
        return self.handle_utterance(text)

    def listen(self) -> str:
        """Record from the mic until silence, transcribe, then act + speak."""
        from jarvis.voice import mic

        # barge-in: if Jarvis is mid-sentence when this fires, shut it up now.
        try:
            self.tts.stop()
        except Exception:
            pass
        # audible "I'm listening" cue so you know the wake word registered
        try:
            import subprocess
            subprocess.Popen(["afplay", "/System/Library/Sounds/Tink.aiff"])
        except Exception:
            pass
        self.hud.set_state(HUDState.LISTENING)
        print("[listen] recording…", flush=True)
        audio = mic.record_until_silence(
            on_chunk=lambda rms: self.hud.set_amplitude(min(1.0, rms * 3.5)))
        text = self.stt.transcribe(audio)
        print(f"[listen] heard: {text!r}", flush=True)
        if not text:
            self.hud.set_state(HUDState.IDLE)
            return ""
        return self.handle_utterance(text)

    def dictate(self) -> str:
        """Record + transcribe ONE utterance and return the text — no acting, no
        speaking. Used by the GUI chat mic so dictated text lands in the composer.
        Runs in the voice agent (the sole mic owner) via the dictate trigger."""
        from jarvis.voice import mic

        try:
            self.tts.stop()
        except Exception:
            pass
        self.hud.set_state(HUDState.LISTENING)
        try:
            audio = mic.record_until_silence(
                on_chunk=lambda rms: self.hud.set_amplitude(min(1.0, rms * 3.5)))
            return self.stt.transcribe(audio)
        finally:
            self.hud.set_state(HUDState.IDLE)

    def menubar(self):
        """Run a macOS menu-bar app: click 'Listen' (or the icon) to talk.

        Lazy-imports rumps. Recording/inference run off the UI thread so the
        bar stays responsive.
        """
        try:
            import rumps  # lazy-imported
        except ImportError as e:
            raise RuntimeError("install rumps to run the Jarvis menu-bar app") from e

        daemon = self

        class _JarvisBar(rumps.App):
            def __init__(self) -> None:
                super().__init__("🟢 Jarvis", quit_button="Quit")
                self.menu = ["Listen"]

            def _run_listen(self) -> None:
                self.title = "🎙 …"
                try:
                    daemon.listen()
                except Exception as e:  # never kill the bar
                    rumps.notification("Jarvis", "voice error", str(e)[:120])
                finally:
                    self.title = "🟢 Jarvis"

            @rumps.clicked("Listen")
            def _listen(self, _) -> None:
                threading.Thread(target=self._run_listen, daemon=True).start()

        app = _JarvisBar()

        # background "Hey Jarvis" wake-word listener (hands-free), if installed
        try:
            from jarvis.voice.wakeword import WakeWord
            wake = WakeWord()
            if wake.available():
                def _wake_loop():
                    try:
                        wake.listen(lambda: daemon.listen())
                    except Exception:
                        pass
                threading.Thread(target=_wake_loop, daemon=True).start()
                app.title = "🟢 Jarvis ·hey"
        except Exception:
            pass

        app.run()
        return app
