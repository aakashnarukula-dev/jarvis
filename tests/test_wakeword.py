from __future__ import annotations

import builtins
import importlib.util

import pytest

from jarvis.voice.wakeword import WakeWord


def test_available_true(monkeypatch):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object())
    assert WakeWord().available() is True


def test_available_false(monkeypatch):
    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    assert WakeWord().available() is False


def test_listen_raises_clear_error_when_missing(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("openwakeword"):
            raise ImportError("no openwakeword")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(RuntimeError, match="install openwakeword"):
        WakeWord().listen(lambda: None)


def test_is_wake_above_threshold():
    assert WakeWord()._is_wake(0.6, threshold=0.5) is True
    assert WakeWord()._is_wake(0.5, threshold=0.5) is True


def test_is_wake_below_threshold():
    assert WakeWord()._is_wake(0.4, threshold=0.5) is False
