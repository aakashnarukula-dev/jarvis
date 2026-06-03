from __future__ import annotations

import importlib.util
import time

from jarvis.voice import mic

# openwakeword consumes 16-bit PCM frames; 1280 samples = 80 ms at 16 kHz.
_FRAME = 1280
_MODEL = "hey_jarvis"  # openWakeWord ships a pretrained "Hey Jarvis" model
_HINT = "install openwakeword for wake-word; or use push-to-talk"
# Reopen the mic stream this often so a plugged/unplugged device gets re-scanned.
_RESCAN_SECONDS = 8.0


class WakeWord:
    """"Hey Jarvis" wake-word listener via openWakeWord, fully local.

    ``listen`` runs a mic loop; on each detection it RELEASES the mic, calls
    ``on_wake`` (which records the actual command on its own stream), debounces,
    then resumes — so only one mic stream is open at a time. Optional deps are
    touched only at call time so importing this module stays cheap.
    """

    def __init__(self, model_name: str = _MODEL, threshold: float = 0.3) -> None:
        self.model_name = model_name
        self.threshold = threshold
        self.model = None
        self._stop = False

    def available(self) -> bool:
        return importlib.util.find_spec("openwakeword") is not None

    def _is_wake(self, score: float, threshold: float = 0.5) -> bool:
        return score >= threshold

    def stop(self) -> None:
        self._stop = True

    def listen(self, on_wake, threshold: float | None = None) -> None:
        threshold = self.threshold if threshold is None else threshold
        try:
            import openwakeword
            from openwakeword.model import Model
        except ImportError as exc:
            raise RuntimeError(_HINT) from exc
        if not mic.available():
            raise RuntimeError("install sounddevice for mic capture:  pip install sounddevice")
        import numpy as np
        import sounddevice as sd

        try:
            openwakeword.utils.download_models()  # idempotent; ensures the model is present
        except Exception:
            pass
        model = self.model or Model(wakeword_models=[self.model_name])

        self._stop = False
        backoff = 1.0
        last_name = None
        while not self._stop:
            detected = False
            # a manual capture (pill click) wants the device -> stand aside
            if mic.mic_preempt.is_set():
                time.sleep(0.1)
                continue
            try:
                # Re-scan + re-resolve on every (re)open so a mic plugged or
                # unplugged AFTER startup is picked up automatically — no restart.
                mic.refresh_devices()
                device = mic.input_device()
                src = mic.device_samplerate(device)  # native rate (e.g. 48 kHz) -> resample
                frame_src = max(1, round(_FRAME * src / mic.SAMPLE_RATE))
                name = mic.input_device_name(device)
                if name != last_name:
                    print(f"[wake] mic = {name}", flush=True)
                    last_name = name
                with mic.mic_lock:  # don't fight a manual capture for the device
                    with sd.InputStream(samplerate=src, channels=1,
                                        dtype="int16", blocksize=frame_src,
                                        device=device) as stream:
                        backoff = 1.0  # mic opened cleanly -> reset
                        _fc, _mlvl = 0, 0.0
                        t0 = time.monotonic()
                        while not self._stop and not mic.mic_preempt.is_set():
                            # Periodically reopen so device changes get re-scanned.
                            if time.monotonic() - t0 > _RESCAN_SECONDS:
                                break
                            data, _ = stream.read(frame_src)
                            native = np.asarray(data[:, 0], dtype=np.int16)
                            # log the mic level every ~2s: ~0.000 => macOS is
                            # feeding silence (no effective mic permission).
                            _mlvl = max(_mlvl, float(
                                np.sqrt(np.mean((native.astype(np.float32) / 32768.0) ** 2))))
                            _fc += 1
                            if _fc % 25 == 0:
                                print(f"[wake] mic level={_mlvl:.3f}", flush=True)
                                _mlvl = 0.0
                            if src != mic.SAMPLE_RATE:
                                frame = mic.resample_to_16k(
                                    native.astype(np.float32), src).astype(np.int16)
                            else:
                                frame = native
                            scores = model.predict(frame)
                            top = max(scores.values()) if scores else 0.0
                            if top > 0.12:  # log near-misses so detection is debuggable
                                print(f"[wake] score={top:.2f}", flush=True)
                            if any(self._is_wake(s, threshold) for s in scores.values()):
                                print(f"[wake] DETECTED hey_jarvis ({top:.2f})", flush=True)
                                detected = True
                                break
            except Exception:
                # mic blocked (no permission) / device gone: back off instead of
                # spinning a flood of CoreAudio errors, then retry. Cap low so a
                # reconnected mic is picked up within a few seconds, not 30.
                time.sleep(backoff)
                backoff = min(backoff * 2, 4.0)
                continue
            if detected and not self._stop:
                try:
                    on_wake()  # mic is free now -> records the spoken command
                except Exception:
                    pass
                time.sleep(0.25)  # brief debounce so one "Hey Jarvis" fires once
                try:
                    model.reset()
                except Exception:
                    pass
