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
        if not np.all(np.isfinite(arr)) or float(np.max(np.abs(arr))) < 1e-4:
            return ""
        result = mlx_whisper.transcribe(arr, path_or_hf_repo=self.model)
        return (result.get("text") or "").strip()


def _load_wav(path: str):
    import wave

    import numpy as np

    with wave.open(path) as w:
        frames = w.readframes(w.getnframes())
    return np.frombuffer(frames, np.int16).astype(np.float32) / 32768.0
