from __future__ import annotations

import time

from jarvis.voice.widget import VoiceWidget


class _FakeHUD:
    def snapshot(self):
        return {"state": "listening", "amplitude": 0.5, "active": True}


class _FakeDaemon:
    def __init__(self):
        self.listened = 0
        self.hud = _FakeHUD()

    def listen(self):
        self.listened += 1


def test_widget_available_reflects_webview(monkeypatch):
    monkeypatch.setattr("importlib.util.find_spec",
                        lambda n: object() if n == "webview" else None)
    assert VoiceWidget(_FakeDaemon()).available() is True
    monkeypatch.setattr("importlib.util.find_spec", lambda n: None)
    assert VoiceWidget(_FakeDaemon()).available() is False


def test_widget_toggle_triggers_listen():
    d = _FakeDaemon()
    assert VoiceWidget(d).toggle() is True
    time.sleep(0.1)                  # toggle runs listen() on a thread
    assert d.listened == 1


def test_widget_module_imports_without_pywebview():
    # constructing/importing never imports webview (lazy in run())
    VoiceWidget(_FakeDaemon())
