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

        if isinstance(audio, str):
            audio = _load_wav(audio)
        result = mlx_whisper.transcribe(audio, path_or_hf_repo=self.model)
        return (result.get("text") or "").strip()


def _load_wav(path: str):
    import wave

    import numpy as np

    with wave.open(path) as w:
        frames = w.readframes(w.getnframes())
    return np.frombuffer(frames, np.int16).astype(np.float32) / 32768.0
