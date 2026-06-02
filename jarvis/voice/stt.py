from __future__ import annotations

import importlib.util

# whisper-small via MLX: runs on the Apple Silicon GPU, free, fully on-device.
_DEFAULT_MODEL = "mlx-community/whisper-small-mlx"
_HINT = "install mlx-whisper for local STT:  pip install mlx-whisper"


class STT:
    """Local speech-to-text via mlx-whisper (Apple Silicon, free, private).

    ``transcribe`` accepts either a 16 kHz mono float32 numpy array (what the
    mic capture produces) or a path to a 16-bit PCM .wav file.
    """

    def __init__(self, model: str = _DEFAULT_MODEL) -> None:
        self.model = model

    def available(self) -> bool:
        return importlib.util.find_spec("mlx_whisper") is not None

    def transcribe(self, audio) -> str:
        if not self.available():
            raise RuntimeError(_HINT)
        import mlx_whisper
        import numpy as np

        if isinstance(audio, str):
            audio = _load_wav(audio)
        # Guard MLX: an empty / too-short / non-finite buffer (what a blocked or
        # silent mic yields) builds a degenerate graph that segfaults libmlx.
        arr = np.ascontiguousarray(np.asarray(audio, dtype=np.float32))
        if arr.size < 1600:  # < 0.1 s at 16 kHz -> nothing was said
            return ""
        peak = float(np.max(np.abs(arr))) if arr.size else 0.0
        # Too quiet = silence/room noise. Whisper hallucinates a repeated token
        # ("qake qake qake…") on such audio, so don't even run it.
        if not np.all(np.isfinite(arr)) or peak < 0.012:
            return ""
        result = mlx_whisper.transcribe(
            arr, path_or_hf_repo=self.model,
            temperature=0.0,
            condition_on_previous_text=False,   # stop the repetition loops
            compression_ratio_threshold=2.2,    # drop low-entropy hallucinations
            logprob_threshold=-1.0,
            no_speech_threshold=0.6,
        )
        text = (result.get("text") or "").strip()
        return "" if _is_hallucination(text) else text


def _is_hallucination(text: str) -> bool:
    """Whisper repeats a token when fed silence/noise: "qake qake qake…" (word
    loop) or "akeakeake…" (char loop). Reject those so they never reach the
    agent or memory."""
    t = (text or "").strip()
    if not t:
        return False
    words = t.split()
    if len(words) >= 6:
        from collections import Counter
        if Counter(words).most_common(1)[0][1] / len(words) > 0.5:
            return True
    compact = t.replace(" ", "")
    if len(compact) >= 16:  # a short unit tiled to fill the string
        for n in range(1, 6):
            unit = compact[:n]
            if unit and compact.startswith(unit * (len(compact) // n)):
                return True
    return False


def _load_wav(path: str):
    import wave

    import numpy as np

    with wave.open(path) as w:
        frames = w.readframes(w.getnframes())
    return np.frombuffer(frames, np.int16).astype(np.float32) / 32768.0
