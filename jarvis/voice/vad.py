"""Continuous voice-activity-detection (VAD) listener for hands-free, wake-word-
free operation.

Premise (the user's words): *"if my USB mic is connected it means I want to
speak."* So when a USB input device is present we skip the "Hey Jarvis" wake
word entirely and just listen: a continuous VAD loop watches the mic, detects
speech onset (RMS sustained above a floor), records the utterance until ~1 s of
trailing silence, transcribes it and hands it to ``daemon.handle_utterance``.

The same loop also gives us **barge-in**: while Jarvis is speaking (``say``
running) we keep reading the mic at a *higher* RMS threshold (to avoid Jarvis's
own audio leaking back in as a false trigger). If the user starts talking we
``tts.stop()`` immediately and capture the new utterance — so you can correct or
redirect mid-sentence.

Mic ownership: the VAD loop holds ``mic.mic_lock`` while it owns the device and
honours ``mic.mic_preempt`` so the pill-click / listen-trigger paths (which use
``mic.record_until_silence``) can borrow the device. When the loop sees
``mic_preempt`` set it drops its stream, waits, and re-opens once the borrower
is done — exactly like the wake-word loop does.

This module touches numpy / sounddevice only at call time, so importing it stays
cheap and keeps ``import jarvis.voice.vad`` clean in environments without audio
deps.
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque

from jarvis.voice import mic
from jarvis.voice.hud import HUDState

# Frame size for the VAD monitor loop. ~32 ms at 16 kHz; we capture at the
# device's native rate (e.g. 48 kHz) so the actual block scales with that.
_FRAME_SECONDS = 0.032

# RMS thresholds (on a -1..1 float32 AC signal, DC removed). A close-talking USB
# mic puts speech well above these; ambient room tone sits below.
#   _ONSET     – idle -> "the user started talking".
#   _BARGE_IN  – while Jarvis is speaking; higher so its own audio (echo on the
#                mic) doesn't self-trigger. A close-talking mic minimises echo,
#                so this can stay only moderately above the onset floor.
# Tuned so it WAITS for real speech: ambient room tone / faint noise (~0.02-0.05)
# stays below; actual speech into a USB mic is ~0.2-0.5. 0.018 was far too low —
# it fired on noise and captured near-silence -> whisper hallucinations.
_ONSET = 0.09
# While Jarvis is speaking, its OWN voice leaks back into the mic. Keep the
# barge-in bar well above that bleed so it doesn't interrupt itself — only your
# (louder, close-mic) voice should trigger it. On a close-talking USB mic the
# bleed is low, so this cleanly separates you from Jarvis. (echo-text suppression
# in the daemon is the backstop if any bleed sneaks through.)
_BARGE_IN = 0.28

# Speech must stay above the threshold for this long before we treat it as a
# real onset (debounces a click/pop or a single noisy frame).
_ONSET_HANG = 0.28

# How long the device-presence cache is trusted before re-querying sounddevice.
_PRESENCE_TTL = 3.0

_presence_cache: tuple[float, bool] | None = None


def usb_mic_present(force: bool = False) -> bool:
    """True if a USB input device is connected.

    Honours ``JARVIS_ALWAYS_LISTEN`` as an override (truthy => always-listen even
    without USB; "0"/"false"/"no"/"off" => never, i.e. force the wake word). When
    unset, the answer is "is there a sounddevice input whose name contains 'USB'".

    Result is cached for a few seconds so a polling caller doesn't hammer
    CoreAudio; pass ``force=True`` to bypass the cache.
    """
    override = os.environ.get("JARVIS_ALWAYS_LISTEN")
    if override is not None:
        return override.strip().lower() not in ("", "0", "false", "no", "off")

    global _presence_cache
    now = time.monotonic()
    if not force and _presence_cache is not None and now - _presence_cache[0] < _PRESENCE_TTL:
        return _presence_cache[1]

    present = _query_usb_present()
    _presence_cache = (now, present)
    return present


def _query_usb_present() -> bool:
    """Ask sounddevice whether any input device's name contains 'USB'."""
    try:
        import sounddevice as sd
    except Exception:
        return False
    try:
        devices = sd.query_devices()
    except Exception:
        return False
    for dev in devices:
        try:
            if int(dev.get("max_input_channels", 0)) <= 0:
                continue
            if "usb" in str(dev.get("name", "")).lower():
                return True
        except Exception:
            continue
    return False


def is_speech(rms: float, *, speaking: bool = False) -> bool:
    """Is this frame's RMS loud enough to count as speech?

    ``speaking=True`` raises the bar to the barge-in threshold so Jarvis's own
    TTS audio bleeding into the mic doesn't trigger a false interruption.
    """
    return rms >= (_BARGE_IN if speaking else _ONSET)


def is_wake_phrase(text: str) -> bool:
    """True if a transcript is the wake phrase 'Wake up Jarvis' (matched loosely
    so 'wakeup jarvis' / 'jarvis wake up' / 'ok jarvis wake up' all count)."""
    t = (text or "").lower()
    return "jarvis" in t and ("wake" in t or "wakeup" in t)


def strip_wake_phrase(text: str) -> str:
    """Drop the wake phrase, returning any trailing command
    ('Wake up Jarvis, open Notes' -> 'open Notes')."""
    import re
    out = re.sub(r"(?i)\b(wake\s*up|wakeup|wake)\b\s*,?\s*jarvis", " ", text or "")
    out = re.sub(r"(?i)jarvis\s*,?\s*\b(wake\s*up|wakeup|wake)\b", " ", out)
    return out.strip(" ,.!?")


class VadListener:
    """Continuous VAD loop: speech onset -> record utterance -> handle it.

    Owns the mic via ``mic.mic_lock`` and yields it on ``mic.mic_preempt`` so the
    pill-click / listen-trigger paths can borrow the device. Runs ``handle_utterance``
    on a worker thread so the loop can keep monitoring for barge-in while Jarvis
    speaks.
    """

    def __init__(
        self,
        onset_threshold: float = _ONSET,
        bargein_threshold: float = _BARGE_IN,
        onset_hang: float = _ONSET_HANG,
        silence_seconds: float = 1.0,
        max_seconds: float = 15.0,
        session_timeout: float = 300.0,  # 5 min of no speech -> back to asleep
        require_usb: bool = False,
    ) -> None:
        self.onset_threshold = onset_threshold
        self.bargein_threshold = bargein_threshold
        self.onset_hang = onset_hang
        self.silence_seconds = silence_seconds
        self.max_seconds = max_seconds
        self.session_timeout = session_timeout
        # USB-presence wake model: listen continuously while a USB mic is
        # connected, and end (sleep) the moment it's unplugged. Disables the idle
        # timeout + junk-streak sleep — only the mic going away ends the session.
        self.require_usb = require_usb
        self._stop = False
        self._worker: threading.Thread | None = None
        # session state: asleep until "Wake up Jarvis"; then awake until 5 min idle
        self._awake = False
        self._last_active = 0.0
        # Consecutive captures that produced no real command (empty / hallucinated
        # / echo). After a few in a row it's just noise — end the session so the
        # "Hey Jarvis" wake word re-arms instead of looping awake forever.
        self._junk_streak = 0
        self._max_junk = 5
        # Barge-in is ON (you can talk over Jarvis), but we ignore the speaker
        # tail/echo for a short cooldown right AFTER it stops speaking.
        self._last_spoke = 0.0
        self._post_speech_cooldown = 0.8

    def stop(self) -> None:
        self._stop = True

    # -- helpers --------------------------------------------------------------

    @staticmethod
    def _rms(frame) -> float:
        """AC RMS of an int16 frame, normalised to -1..1 (DC offset removed —
        cheap USB ADCs report a constant offset that raw RMS would read as
        signal)."""
        import numpy as np

        if frame.size == 0:
            return 0.0
        f = frame.astype(np.float32) / 32768.0
        f = f - float(np.mean(f))
        return float(np.sqrt(np.mean(f ** 2)))

    def _speaking(self, daemon) -> bool:
        try:
            return daemon.hud.state is HUDState.SPEAKING
        except Exception:
            return False

    # -- main loop ------------------------------------------------------------

    def run(self, daemon, stop: "threading.Event | None" = None) -> None:
        """Block-run the VAD loop. ``stop`` is an optional ``threading.Event``;
        ``self.stop()`` also ends it."""
        if not mic.available():
            raise RuntimeError(
                "install sounddevice for mic capture:  pip install sounddevice")
        import numpy as np
        import sounddevice as sd

        _mode = "until USB unplugged" if self.require_usb else "auto-sleep after 5 min idle"
        print(f"[voice] awake — listening ({_mode})", flush=True)
        self._stop = False
        self._last_active = time.time()  # start the 5-min session window
        self._junk_streak = 0
        backoff = 1.0
        # Awake: keep the pill LIT (listening) between utterances so you can see
        # it's on. handle_utterance returns to this resting state after replying.
        try:
            daemon.resting_state = HUDState.LISTENING
            daemon.hud.set_state(HUDState.LISTENING)
        except Exception:
            pass

        def stopping() -> bool:
            return self._stop or (stop is not None and stop.is_set())

        def sleep_idle() -> None:
            # Asleep: dim the pill (and reset the resting state) so it never gets
            # stuck showing the lit "listening" colour while the mic is unplugged.
            try:
                daemon.resting_state = HUDState.IDLE
                daemon.hud.set_state(HUDState.IDLE)
            except Exception:
                pass

        while not stopping():
            # A manual capture (pill click / listen trigger) wants the device.
            if mic.mic_preempt.is_set():
                time.sleep(0.1)
                continue
            try:
                # Re-resolve on each (re)open so we always use the ACTIVE mic
                # (USB if connected, else the built-in) and follow device changes.
                device = mic.input_device()
                src = mic.device_samplerate(device)
                block = max(1, int(src * _FRAME_SECONDS))
                step = block / float(src)
                with mic.mic_lock:
                    with sd.InputStream(samplerate=src, channels=1, dtype="int16",
                                        blocksize=block, device=device) as stream:
                        backoff = 1.0
                        above = 0.0  # seconds of sustained speech so far
                        # Rolling pre-roll: keep ~0.5 s of audio BEFORE we confirm
                        # an onset, so the leading syllable (the "Clo-" of "Close")
                        # isn't clipped during the onset-hang -> better transcripts.
                        preroll = deque(maxlen=max(2, int(0.5 / step)))
                        while not stopping() and not mic.mic_preempt.is_set():
                            data, _ = stream.read(block)
                            frame = np.asarray(data[:, 0], dtype=np.int16)
                            preroll.append(frame)
                            rms = self._rms(frame)
                            speaking = self._speaking(daemon)
                            if speaking:
                                self._last_spoke = time.time()

                            # 5 min of no speech -> end the session (Hey-Jarvis model
                            # only; USB-presence mode listens until the mic is gone).
                            if not self.require_usb and not speaking and \
                                    time.time() - self._last_active > self.session_timeout:
                                print("[voice] session ended (5 min idle) — say 'Hey Jarvis'",
                                      flush=True)
                                sleep_idle()
                                return

                            # Brief cooldown AFTER Jarvis stops speaking, to skip the
                            # speaker tail/echo. During speech we DO keep listening
                            # (at the higher barge-in bar) so you can interrupt.
                            if not speaking and (time.time() - self._last_spoke
                                                 < self._post_speech_cooldown):
                                above = 0.0
                                continue

                            # speaking=True raises the bar to _BARGE_IN so Jarvis's
                            # own bleed doesn't self-trigger — only your (louder,
                            # close-mic) voice does.
                            if not is_speech(rms, speaking=speaking):
                                above = 0.0
                                continue
                            above += step
                            if above < self.onset_hang:
                                continue

                            if speaking:  # you talked over Jarvis -> stop it and listen
                                print("[vad] barge-in (stopping Jarvis)", flush=True)
                                try:
                                    daemon.interrupt()
                                except Exception:
                                    pass
                            print(f"[vad] speech onset rms={rms:.3f}", flush=True)
                            # We hold mic_lock here; capture the rest on this same
                            # stream, prefixed with the pre-roll so the leading
                            # syllable survives, then hand it off.
                            leading = np.concatenate(list(preroll))
                            real = self._capture_and_handle(daemon, stream, src, block,
                                                            step, leading=leading)
                            if real:
                                self._junk_streak = 0
                            elif not self.require_usb:
                                # Hey-Jarvis model: after a noise/echo streak, sleep
                                # so the wake word re-arms. USB mode keeps listening.
                                self._junk_streak += 1
                                if self._junk_streak >= self._max_junk:
                                    print("[voice] only noise/echo — sleeping; "
                                          "say 'Hey Jarvis' to wake", flush=True)
                                    sleep_idle()
                                    return
                            above = 0.0
            except Exception:
                # Mic blocked / device vanished: back off instead of spinning a
                # flood of CoreAudio errors, then retry. Re-check USB presence —
                # if the mic was unplugged the caller will switch us off.
                time.sleep(backoff)
                backoff = min(backoff * 2, 30.0)
                continue
        # Any exit (e.g. the USB monitor called stop()) leaves the pill idle.
        sleep_idle()

    def _capture_and_handle(self, daemon, stream, src, block, step, leading) -> bool:
        """Record the rest of the utterance on the already-open ``stream`` until
        ~``silence_seconds`` of quiet, transcribe, then handle it end-to-end.
        Returns True if a real command was heard (False for empty/hallucinated).

        Runs the think+speak step on a worker thread so the surrounding VAD loop
        regains the mic immediately and can barge in on the reply."""
        import numpy as np

        daemon.hud.set_state(HUDState.LISTENING)
        chunks = [leading.astype(np.float32) / 32768.0]
        silent = 0.0
        elapsed = 0.0
        peak = self._rms(leading)  # loudest speech so far -> adaptive end threshold
        while elapsed < self.max_seconds:
            data, _ = stream.read(block)
            frame = np.asarray(data[:, 0], dtype=np.int16)
            rms = self._rms(frame)
            chunks.append(frame.astype(np.float32) / 32768.0)
            try:
                daemon.hud.set_amplitude(min(1.0, rms * 3.5))
            except Exception:
                pass
            peak = max(peak, rms)
            # End-of-speech is RELATIVE to how loud you were talking, so a steady
            # fan/AC/background floor doesn't keep the recording open. "Silent" =
            # dropped to ~35% of your speech peak (with a sane minimum floor).
            silence_threshold = max(self.onset_threshold * 0.55, 0.35 * peak)
            if rms > silence_threshold:
                silent = 0.0
            else:
                silent += step
                if silent >= self.silence_seconds:
                    break
            elapsed += step

        audio16 = mic.resample_to_16k(np.concatenate(chunks), src)
        try:
            text = daemon.stt.transcribe(audio16)
        except Exception:
            text = ""
        print(f"[vad] heard: {text!r}", flush=True)

        def _idle() -> None:
            try:
                # back to the resting look (lit while awake, dim while asleep)
                daemon.hud.set_state(getattr(daemon, "resting_state", HUDState.IDLE))
            except Exception:
                pass

        if not text or daemon.is_echo(text):
            if text:
                print("[vad] dropped self-echo", flush=True)
            _idle()
            return False

        # Active session: handle every utterance and reset the 5-min idle timer.
        # (Waking from asleep is handled by the "Hey Jarvis" detector upstream.)
        self._last_active = time.time()

        # Hand off the think+speak step. We DON'T join it: returning lets the VAD
        # loop reclaim the mic so it can barge in on the spoken reply.
        def _handle() -> None:
            try:
                daemon.handle_utterance(text)
            except Exception:
                pass

        self._worker = threading.Thread(target=_handle, daemon=True)
        self._worker.start()
        return True
