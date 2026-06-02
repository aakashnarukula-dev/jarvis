from __future__ import annotations

import importlib.util
import time

from jarvis.voice import mic

# openwakeword consumes 16-bit PCM frames; 1280 samples = 80 ms at 16 kHz.
_FRAME = 1280
_MODEL = "hey_jarvis"  # openWakeWord ships a pretrained "Hey Jarvis" model
_HINT = "install openwakeword for wake-word; or use push-to-talk"


class WakeWord:
    """"Hey Jarvis" wake-word listener via openWakeWord, fully local.

    ``listen`` runs a mic loop; on each detection it RELEASES the mic, calls
    ``on_wake`` (which records the actual command on its own stream), debounces,
    then resumes — so only one mic stream is open at a time. Optional deps are
    touched only at call time so importing this module stays cheap.
    """

    def __init__(self, model_name: str = _MODEL, threshold: float = 0.5) -> None:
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
        while not self._stop:
            detected = False
            try:
                with sd.InputStream(samplerate=mic.SAMPLE_RATE, channels=1,
                                    dtype="int16", blocksize=_FRAME,
                                    device=mic.input_device()) as stream:
                    backoff = 1.0  # mic opened cleanly -> reset
                    while not self._stop:
                        data, _ = stream.read(_FRAME)
                        frame = np.asarray(data[:, 0], dtype=np.int16)
                        scores = model.predict(frame)
                        if any(self._is_wake(s, threshold) for s in scores.values()):
                            detected = True
                            break
            except Exception:
                # mic blocked (no permission) / device gone: back off instead of
                # spinning a flood of CoreAudio -50 errors, then retry.
                time.sleep(backoff)
                backoff = min(backoff * 2, 30.0)
                continue
            if detected and not self._stop:
                try:
                    on_wake()  # mic is free now -> records the spoken command
                except Exception:
                    pass
                time.sleep(0.6)  # debounce so one "Hey Jarvis" fires once
                try:
                    model.reset()
                except Exception:
                    pass
