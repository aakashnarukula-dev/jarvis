from __future__ import annotations

import importlib.util
import os

# whisper-small via MLX: best speed/accuracy on this M4 — benchmarked at ~0.4s
# vs 3.5s (medium) / 6.5s (large-v3-turbo), and the pre-roll fix solved the
# clipped-leading-word errors that looked like a model problem. Free, on-device,
# multilingual (English/Telugu). Override with JARVIS_STT_MODEL.
_DEFAULT_MODEL = os.environ.get(
    "JARVIS_STT_MODEL", "mlx-community/whisper-small-mlx")
_HINT = "install mlx-whisper for local STT:  pip install mlx-whisper"

# The user speaks only English + Telugu; anything else Whisper "detects" on noise
# is a hallucination and gets dropped.
_ALLOWED_LANGS = frozenset({"en", "te"})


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
        # The user only speaks English/Telugu. Noise often decodes to a stock
        # caption in some OTHER language (e.g. Japanese "ご視聴ありがとうございました")
        # — if Whisper detected a language outside en/te, it's a hallucination.
        lang = str(result.get("language") or "").lower()
        if lang and lang not in _ALLOWED_LANGS:
            return ""
        text = (result.get("text") or "").strip()
        return "" if _is_hallucination(text) else text


# Coherent phrases Whisper invents from silence/room tone (it was trained on
# YouTube, so quiet audio decodes to these stock captions). They'd otherwise be
# treated as real commands and keep the listening session awake on noise alone.
_HALLUCINATION_PHRASES = frozenset({
    "thank you", "thank you.", "thanks for watching", "thank you for watching",
    "thanks for watching!", "thank you for watching!", "please subscribe",
    "like and subscribe", "see you next time", "i'll see you next time",
    "you", "bye", "bye-bye", "okay", "ok", "so", ".", "..", "...",
    "subtitles by the amara.org community", "subscribe", "thanks", "thank you so much",
})


def _is_hallucination(text: str) -> bool:
    """Whisper repeats a token when fed silence/noise: "qake qake qake…" (word
    loop) or "akeakeake…" (char loop). It also invents stock YouTube captions
    ("thank you for watching"). Reject those so they never reach the agent,
    memory, or the idle timer."""
    t = (text or "").strip()
    if not t:
        return False
    if t.lower().strip(" .!?,") in _HALLUCINATION_PHRASES:
        return True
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
