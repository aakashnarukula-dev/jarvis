from __future__ import annotations

import importlib.util
import os

SAMPLE_RATE = 16000  # what whisper expects


def available() -> bool:
    return importlib.util.find_spec("sounddevice") is not None


def input_device():
    """Mic to use: JARVIS_MIC_DEVICE (index or name substring) if set, else the
    system default. Lets you target a USB mic without making it the default."""
    dev = os.environ.get("JARVIS_MIC_DEVICE")
    if not dev:
        return None
    return int(dev) if dev.isdigit() else dev


def record_until_silence(max_seconds: float = 12.0, silence_seconds: float = 1.2,
                         threshold: float = 0.015, on_chunk=None):
    """Capture mono 16 kHz audio from the default mic until ~``silence_seconds``
    of quiet follow speech (or ``max_seconds``). Returns a float32 numpy array.

    Needs the ``sounddevice`` package + mic permission. Push-to-talk: call this
    when the user triggers listening.
    """
    if not available():
        raise RuntimeError("install sounddevice for mic capture:  pip install sounddevice")
    import numpy as np
    import sounddevice as sd

    step = 0.1
    block = int(SAMPLE_RATE * step)
    chunks: list = []
    started = False
    silent = 0.0
    elapsed = 0.0
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                        blocksize=block, device=input_device()) as stream:
        while elapsed < max_seconds:
            data, _ = stream.read(block)
            mono = data[:, 0]
            chunks.append(mono.copy())
            rms = float(np.sqrt(np.mean(mono ** 2))) if mono.size else 0.0
            if on_chunk:
                try:
                    on_chunk(rms)
                except Exception:
                    pass
            if rms > threshold:
                started, silent = True, 0.0
            elif started:
                silent += step
                if silent >= silence_seconds:
                    break
            elapsed += step
    if not chunks:
        return np.zeros(0, dtype="float32")
    return np.concatenate(chunks)
