from __future__ import annotations

import importlib.util
import os
import subprocess
import threading
import time

SAMPLE_RATE = 16000  # what whisper + openWakeWord expect

_usb_audio_cache: tuple[float, bool] = (0.0, False)

# Only one capture can own the (often exclusive) input device at a time. The
# wake-word loop streams continuously; a manual/triggered capture must preempt
# it. ``mic_preempt`` asks the wake-word loop to drop the device; ``mic_lock``
# then hands exclusive access to whoever holds it.
mic_lock = threading.RLock()
mic_preempt = threading.Event()


def available() -> bool:
    return importlib.util.find_spec("sounddevice") is not None


def input_device():
    """Mic to use: JARVIS_MIC_DEVICE (index or name substring) if set; else a
    connected USB mic (preferred — close-talking); else the system default.

    We target the USB mic EXPLICITLY by name (not via the system default) so a
    disconnect/reconnect is picked up even when macOS doesn't switch the default
    input automatically."""
    dev = os.environ.get("JARVIS_MIC_DEVICE")
    if dev:
        return int(dev) if dev.isdigit() else dev
    return _usb_input_device()  # USB mic name, or None -> system default


def _usb_input_device():
    """Name of a connected USB input device, or None if there isn't one."""
    try:
        import sounddevice as sd
        for d in sd.query_devices():
            if int(d.get("max_input_channels", 0)) > 0 and \
                    "usb" in str(d.get("name", "")).lower():
                return str(d["name"])
    except Exception:
        pass
    return None


def refresh_devices() -> None:
    """Force PortAudio to re-scan audio devices so a mic plugged/unplugged AFTER
    the process started is seen (PortAudio caches the device list — and the
    default device — at init). Call this only when no stream is open. No-op if
    sounddevice is missing or the reinit fails."""
    try:
        import sounddevice as sd
        sd._terminate()
        sd._initialize()
    except Exception:
        pass


def usb_audio_connected() -> bool:
    """Whether a USB audio (mic) device is connected, via `system_profiler` —
    which queries CoreAudio directly and does NOT touch PortAudio, so it's safe
    to poll while an audio stream is open (unlike refresh_devices). Cached ~1s."""
    global _usb_audio_cache
    now = time.monotonic()
    if now - _usb_audio_cache[0] < 1.0:
        return _usb_audio_cache[1]
    present = False
    try:
        out = subprocess.run(["system_profiler", "SPAudioDataType"],
                             capture_output=True, text=True, timeout=6).stdout
        present = "usb" in (out or "").lower()
    except Exception:
        present = False
    _usb_audio_cache = (now, present)
    return present


def input_device_name(device=None) -> str:
    """Human-readable name of the resolved input device (for logging)."""
    try:
        import sounddevice as sd
        return str(sd.query_devices(device, kind="input").get("name", "?"))
    except Exception:
        return "?"


def device_samplerate(device=None) -> int:
    """Native capture rate of the chosen input device. Most USB mics run at
    48 kHz and PortAudio/CoreAudio refuse to open them at 16 kHz (PaErrorCode
    -9986 / AudioUnit -10851), so we capture native and resample. Falls back to
    48 kHz, then 16 kHz."""
    try:
        import sounddevice as sd
        info = sd.query_devices(device, kind="input")
        rate = int(round(float(info["default_samplerate"])))
        return rate if rate > 0 else 48000
    except Exception:
        return 48000


def resample_to_16k(audio, src_rate: int):
    """Resample a float32 mono array to 16 kHz (anti-aliased via scipy; linear
    interpolation if scipy is missing)."""
    import numpy as np

    audio = np.asarray(audio, dtype=np.float32)
    if src_rate == SAMPLE_RATE or audio.size == 0:
        return audio
    try:
        from math import gcd

        from scipy.signal import resample_poly
        g = gcd(int(src_rate), SAMPLE_RATE)
        return resample_poly(audio, SAMPLE_RATE // g, src_rate // g).astype(np.float32)
    except Exception:
        n = max(0, int(round(audio.size * SAMPLE_RATE / src_rate)))
        if n == 0:
            return np.zeros(0, dtype=np.float32)
        idx = np.linspace(0, audio.size - 1, n)
        return np.interp(idx, np.arange(audio.size), audio).astype(np.float32)


def record_until_silence(max_seconds: float = 12.0, silence_seconds: float = 1.2,
                         threshold: float = 0.015, on_chunk=None):
    """Capture mono audio from the mic until ~``silence_seconds`` of quiet follow
    speech (or ``max_seconds``), then return a 16 kHz float32 numpy array.

    Captures at the device's native rate (e.g. 48 kHz for a USB mic) and
    resamples to 16 kHz so whisper/openWakeWord get what they expect. Needs the
    ``sounddevice`` package + mic permission.
    """
    if not available():
        raise RuntimeError("install sounddevice for mic capture:  pip install sounddevice")
    import numpy as np
    import sounddevice as sd

    device = input_device()
    src = device_samplerate(device)
    step = 0.1
    block = int(src * step)
    chunks: list = []
    started = False
    silent = 0.0
    elapsed = 0.0
    mic_preempt.set()  # ask the wake-word loop to release the device
    try:
        with mic_lock:  # exclusive access while we record
            mic_preempt.clear()
            with sd.InputStream(samplerate=src, channels=1, dtype="float32",
                                blocksize=block, device=device) as stream:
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
    finally:
        mic_preempt.clear()
    if not chunks:
        return np.zeros(0, dtype="float32")
    return resample_to_16k(np.concatenate(chunks), src)
