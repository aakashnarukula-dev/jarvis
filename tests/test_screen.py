from __future__ import annotations

from jarvis.tools.screen import ClickElementTool, ReadScreenTool, TypeIntoTool
from jarvis.types import Risk


def test_risk_tiers():
    assert ReadScreenTool().risk({}) is Risk.AUTO
    assert ClickElementTool().risk({}) is Risk.ASK
    assert TypeIntoTool().risk({}) is Risk.ASK


def test_read_screen_formats_labelled_elements(monkeypatch):
    els = [
        {"role": "AXButton", "title": "Send", "value": "", "x": 100.0, "y": 200.0, "w": 60.0, "h": 24.0},
        {"role": "AXStaticText", "title": "", "value": "", "x": 0.0, "y": 0.0, "w": 0, "h": 0},  # unlabelled -> dropped
        {"role": "AXTextField", "title": "To", "value": "alice", "x": 10.0, "y": 20.0, "w": 200.0, "h": 22.0},
    ]
    monkeypatch.setattr("jarvis.tools.screen.Perception.elements", lambda self, app=None: els)
    out = ReadScreenTool().run({})
    assert out.ok
    assert "AXButton: Send @(100,200)" in out.output
    assert "AXTextField: To @(10,20)" in out.output
    assert "AXStaticText" not in out.output  # unlabelled dropped


def test_read_screen_falls_back_to_ocr(monkeypatch):
    monkeypatch.setattr("jarvis.tools.screen.Perception.elements", lambda self, app=None: [])
    monkeypatch.setattr("jarvis.tools.screen.Perception.screen_text", lambda self, path=None: "OCR text here")
    out = ReadScreenTool().run({})
    assert out.ok and "OCR fallback" in out.output and "OCR text here" in out.output


def test_click_element_calls_perception(monkeypatch):
    calls = {}
    monkeypatch.setattr("jarvis.tools.screen.Perception.click_label",
                        lambda self, label, app=None: calls.setdefault("label", label) or True)
    out = ClickElementTool().run({"label": "Send"})
    assert out.ok and calls["label"] == "Send"


def test_click_element_not_found(monkeypatch):
    monkeypatch.setattr("jarvis.tools.screen.Perception.click_label", lambda self, label, app=None: False)
    out = ClickElementTool().run({"label": "Nope"})
    assert not out.ok and "Nope" in out.error


def test_type_into_calls_set_value(monkeypatch):
    captured = {}
    monkeypatch.setattr("jarvis.tools.screen.Perception.set_value",
                        lambda self, label, text, app=None: captured.update(label=label, text=text) or True)
    out = TypeIntoTool().run({"label": "To", "text": "bob@x.com"})
    assert out.ok and captured == {"label": "To", "text": "bob@x.com"}
