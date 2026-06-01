from __future__ import annotations

import sys
import types

from jarvis.tools.whatsapp_mac import WhatsAppReadTool, WhatsAppSendTool
from jarvis.types import Risk

_TEXTAREA = {"role": "AXTextArea", "title": "", "value": "", "x": 1000.0, "y": 900.0,
             "w": 200.0, "h": 30.0}
_MSGS = [
    {"role": "AXButton", "title": "Message from Bhanu Akka, Okay", "value": "", "x": 1, "y": 1},
    {"role": "AXButton", "title": "Your message, Hi ra", "value": "", "x": 1, "y": 2},
    {"role": "AXButton", "title": "Photo", "value": "", "x": 1, "y": 3},  # not a message
]


def test_risk_tiers():
    assert WhatsAppReadTool().risk({}) is Risk.AUTO
    assert WhatsAppSendTool().risk({}) is Risk.ASK  # outward send always asks


def test_read_returns_messages(monkeypatch):
    monkeypatch.setattr("jarvis.tools.whatsapp_mac._activate", lambda: None)
    monkeypatch.setattr("jarvis.tools.whatsapp_mac.Perception.elements",
                        lambda self, app=None, limit=600: _MSGS)
    out = WhatsAppReadTool().run({})
    assert out.ok
    assert "Bhanu Akka" in out.output and "Hi ra" in out.output
    assert "Photo" not in out.output  # only 'message' buttons


def test_send_pastes_and_presses_enter(monkeypatch):
    calls = []
    fake_pg = types.SimpleNamespace(
        click=lambda *a, **k: calls.append(("click", a)),
        hotkey=lambda *a: calls.append(("hotkey", a)),
        press=lambda k: calls.append(("press", k)),
    )
    monkeypatch.setitem(sys.modules, "pyautogui", fake_pg)
    monkeypatch.setattr("jarvis.tools.whatsapp_mac._activate", lambda: None)
    monkeypatch.setattr("jarvis.tools.whatsapp_mac.Perception.elements",
                        lambda self, app=None, limit=600: [_TEXTAREA])
    copied = {}
    monkeypatch.setattr("jarvis.tools.whatsapp_mac.subprocess.run",
                        lambda argv, **k: copied.update(argv=argv, input=k.get("input")))

    out = WhatsAppSendTool().run({"text": "Ala unnav ra"})
    assert out.ok and "sent" in out.output
    assert copied["argv"] == ["pbcopy"] and copied["input"] == b"Ala unnav ra"
    assert ("hotkey", ("command", "v")) in calls and ("press", "enter") in calls


def test_send_contact_not_found(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyautogui", types.SimpleNamespace(
        click=lambda *a, **k: None, hotkey=lambda *a: None, press=lambda k: None))
    monkeypatch.setattr("jarvis.tools.whatsapp_mac._activate", lambda: None)
    monkeypatch.setattr("jarvis.tools.whatsapp_mac.Perception.click_label",
                        lambda self, label, app=None: False)
    out = WhatsAppSendTool().run({"text": "hi", "contact": "Nobody"})
    assert not out.ok and "Nobody" in out.error
