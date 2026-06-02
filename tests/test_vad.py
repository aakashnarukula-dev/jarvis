from __future__ import annotations

import sys
import types

import pytest

from jarvis.voice import vad
from jarvis.voice.vad import VadListener, is_speech, usb_mic_present


@pytest.fixture(autouse=True)
def _clear_presence_cache(monkeypatch):
    # The presence query is cached for a few seconds; reset between tests and
    # make sure no stray override leaks in from the environment.
    monkeypatch.setattr(vad, "_presence_cache", None)
    monkeypatch.delenv("JARVIS_ALWAYS_LISTEN", raising=False)


# ---- is_speech -------------------------------------------------------------

def test_is_speech_onset_threshold():
    assert is_speech(vad._ONSET) is True
    assert is_speech(vad._ONSET - 0.001) is False


def test_is_speech_higher_bar_while_speaking():
    # A frame loud enough for onset must NOT trigger barge-in (echo guard); only
    # the louder barge-in threshold counts while Jarvis is speaking.
    mid = (vad._ONSET + vad._BARGE_IN) / 2
    assert is_speech(mid, speaking=False) is True
    assert is_speech(mid, speaking=True) is False
    assert is_speech(vad._BARGE_IN, speaking=True) is True


# ---- usb_mic_present -------------------------------------------------------

def _fake_sd(devices):
    return types.SimpleNamespace(query_devices=lambda: devices)


def test_usb_mic_present_true_when_usb_input(monkeypatch):
    devices = [
        {"name": "MacBook Pro Microphone", "max_input_channels": 1},
        {"name": "Blue Yeti USB Microphone", "max_input_channels": 2},
    ]
    monkeypatch.setitem(sys.modules, "sounddevice", _fake_sd(devices))
    assert usb_mic_present() is True


def test_usb_mic_present_false_without_usb(monkeypatch):
    devices = [
        {"name": "MacBook Pro Microphone", "max_input_channels": 1},
        {"name": "USB Audio Speakers", "max_input_channels": 0},  # output-only USB
    ]
    monkeypatch.setitem(sys.modules, "sounddevice", _fake_sd(devices))
    assert usb_mic_present() is False


def test_usb_mic_present_false_when_sounddevice_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", None)
    # importing None raises -> treated as "no USB mic".
    assert usb_mic_present() is False


def test_env_override_forces_always_listen(monkeypatch):
    monkeypatch.setenv("JARVIS_ALWAYS_LISTEN", "1")
    # No sounddevice at all, but the override wins.
    monkeypatch.setitem(sys.modules, "sounddevice", None)
    assert usb_mic_present() is True


def test_env_override_forces_wakeword(monkeypatch):
    monkeypatch.setenv("JARVIS_ALWAYS_LISTEN", "0")
    devices = [{"name": "Blue Yeti USB", "max_input_channels": 2}]
    monkeypatch.setitem(sys.modules, "sounddevice", _fake_sd(devices))
    assert usb_mic_present() is False  # override beats the present USB mic


# ---- VadListener.run guard -------------------------------------------------

def test_run_raises_without_sounddevice(monkeypatch):
    monkeypatch.setattr(vad.mic, "available", lambda: False)
    with pytest.raises(RuntimeError, match="sounddevice"):
        VadListener().run(object())


def test_is_wake_phrase():
    from jarvis.voice.vad import is_wake_phrase, strip_wake_phrase
    assert is_wake_phrase("wake up jarvis")
    assert is_wake_phrase("wakeup jarvis")
    assert is_wake_phrase("jarvis wake up")
    assert not is_wake_phrase("open notes")
    assert not is_wake_phrase("hey there")
    assert strip_wake_phrase("wake up jarvis, open notes") == "open notes"
    assert strip_wake_phrase("wake up jarvis") == ""
