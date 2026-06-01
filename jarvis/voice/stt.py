from __future__ import annotations

import importlib.util

_INSTALL_HINT = "install whisper.cpp/openai-whisper for local STT"


class STT:
    """Pluggable local speech-to-text. Backends are lazy-imported on use."""

    def __init__(self, backend: str = "whisper", model: str = "base") -> None:
        self.backend = backend
        self.model = model

    def available(self) -> bool:
        if self.backend == "whisper":
            return importlib.util.find_spec("whisper") is not None
        return False

    def transcribe(self, wav_path: str) -> str:
        if self.backend != "whisper":
            raise RuntimeError(f"unknown STT backend: {self.backend!r}")
        if not self.available():
            raise RuntimeError(_INSTALL_HINT)
        import whisper  # lazy: only imported when actually transcribing

        model = whisper.load_model(self.model)
        result = model.transcribe(str(wav_path))
        return (result.get("text") or "").strip()
