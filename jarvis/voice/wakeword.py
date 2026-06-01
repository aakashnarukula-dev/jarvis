from __future__ import annotations

import importlib.util

from jarvis.voice import mic

# openwakeword consumes 16-bit PCM frames; 1280 samples = 80 ms at 16 kHz.
_FRAME = 1280
_HINT = "install openwakeword for wake-word; or use push-to-talk"


class WakeWord:
    """Wake-word listener ("Hey Jarvis") via openwakeword, with graceful
    degradation when the optional dependency is absent.

    ``listen`` opens a mic stream and invokes ``on_wake`` each time the phrase
    is detected above ``threshold``. The openwakeword/mic parts are only
    touched at call time so importing this module stays cheap and dependency
    free.
    """

    def __init__(self, phrase: str = "hey jarvis", model=None) -> None:
        self.phrase = phrase
        self.model = model

    def available(self) -> bool:
        return importlib.util.find_spec("openwakeword") is not None

    def _is_wake(self, score: float, threshold: float = 0.5) -> bool:
        return score >= threshold

    def listen(self, on_wake, threshold: float = 0.5) -> None:
        try:
            from openwakeword.model import Model
        except ImportError as exc:
            raise RuntimeError(_HINT) from exc
        if not mic.available():
            raise RuntimeError(
                "install sounddevice for mic capture:  pip install sounddevice"
            )
        import numpy as np
        import sounddevice as sd

        model = self.model or Model(wakeword_models=[self.phrase])
        with sd.InputStream(samplerate=mic.SAMPLE_RATE, channels=1,
                            dtype="int16", blocksize=_FRAME) as stream:
            while True:
                data, _ = stream.read(_FRAME)
                frame = np.asarray(data[:, 0], dtype=np.int16)
                scores = model.predict(frame)
                if any(self._is_wake(s, threshold) for s in scores.values()):
                    on_wake()
