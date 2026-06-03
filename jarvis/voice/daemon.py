from __future__ import annotations

import re
import threading
from collections import deque
from typing import Any

from jarvis.voice.hud import HUD, HUDState
from jarvis.voice.stt import STT
from jarvis.voice.tts import TTS


def _norm(text: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace — for comparing a mic
    capture against what Jarvis just said (echo detection)."""
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower()).split())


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
        # Turn serialization. The Agent holds shared conversation state, so two
        # overlapping run()s corrupt it AND double-speak. We allow exactly one
        # turn at a time; a newer utterance bumps `_generation` to supersede an
        # older one (barge-in = "answer my new thing, drop the old reply").
        self._turn_lock = threading.Lock()
        self._gen_lock = threading.Lock()
        self._generation = 0
        # Last few things Jarvis SAID — used to drop mic captures that are just
        # the speaker echo of its own voice (the self-reply loop).
        self._recent_spoken: deque[str] = deque(maxlen=6)
        # The state the pill returns to between utterances. While awake/listening
        # (USB mic connected) the VAD sets this to LISTENING so the widget stays
        # lit; it's IDLE (dim) only when asleep.
        self.resting_state = HUDState.IDLE

    def is_echo(self, text: str) -> bool:
        """True if a captured utterance is mostly the echo of something Jarvis
        recently spoke (>=60% of its words appear in a recent reply)."""
        words = set(_norm(text).split())
        if not words:
            return False
        for said in self._recent_spoken:
            said_words = set(said.split())
            if said_words and len(words & said_words) / len(words) >= 0.6:
                return True
        return False

    def interrupt(self) -> None:
        """Supersede any in-flight turn: bump the generation (so a turn still
        generating won't speak its now-stale reply) and cut current speech.
        Called the instant a barge-in onset is detected."""
        with self._gen_lock:
            self._generation += 1
        try:
            self.tts.stop()
        except Exception:
            pass

    def handle_utterance(self, text: str) -> str:
        # Claim this turn. Bumping first means any older in-flight turn is now
        # superseded and will bail before speaking.
        with self._gen_lock:
            self._generation += 1
            my_gen = self._generation
        try:
            self.tts.stop()  # cut any audio still playing from the previous turn
        except Exception:
            pass
        # One turn at a time. If an older turn is still generating we wait for it
        # (the LLM call isn't cancellable), but it won't speak once superseded.
        with self._turn_lock:
            if my_gen != self._generation:  # a newer utterance already arrived
                self.hud.set_state(self.resting_state)
                return ""
            self.hud.set_state(HUDState.THINKING)
            reply = self.agent.run(text)
            if my_gen != self._generation:  # superseded while we were thinking
                self.hud.set_state(self.resting_state)
                return reply
            self.hud.set_state(HUDState.SPEAKING)
            norm = _norm(reply)
            if norm:
                self._recent_spoken.append(norm)  # so we can ignore its echo
            self.tts.speak(reply)
            if my_gen == self._generation:
                self.hud.set_state(self.resting_state)  # back to lit (awake) / dim (asleep)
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
        # futuristic "I'm listening" cue so you know it woke / registered you
        try:
            from jarvis.voice import sounds
            sounds.play_wake()
        except Exception:
            pass
        self.hud.set_state(HUDState.LISTENING)
        print("[listen] recording…", flush=True)
        audio = mic.record_until_silence(
            on_chunk=lambda rms: self.hud.set_amplitude(min(1.0, rms * 3.5)))
        text = self.stt.transcribe(audio)
        print(f"[listen] heard: {text!r}", flush=True)
        if not text or self.is_echo(text):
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
