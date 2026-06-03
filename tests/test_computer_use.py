from __future__ import annotations

import jarvis.tools.browser_read as br
import jarvis.tools.screen as screen
from jarvis.tools.browser_read import BrowserReadTool
from jarvis.tools.screen import ClickElementTool, ReadAppTool, ReadScreenTool, TypeIntoTool
from jarvis.types import Risk


# --------------------------------------------------------------------------- #
# screen.py — Accessibility permission + read_app
# --------------------------------------------------------------------------- #

def test_risk_tiers():
    assert ReadScreenTool().risk({}) is Risk.AUTO
    assert ReadAppTool().risk({}) is Risk.AUTO
    assert ClickElementTool().risk({}) is Risk.ASK
    assert TypeIntoTool().risk({}) is Risk.ASK


def test_read_screen_untrusted_gives_actionable_error(monkeypatch):
    # No labelled elements, no OCR text, and AX explicitly NOT trusted ->
    # the clear "grant Accessibility" instruction, not an empty/vague error.
    monkeypatch.setattr("jarvis.tools.screen.Perception.elements", lambda self, app=None: [])
    monkeypatch.setattr("jarvis.tools.screen.Perception.screen_text", lambda self, path=None: "")
    monkeypatch.setattr(screen, "_ax_trusted", lambda: False)
    out = ReadScreenTool().run({})
    assert not out.ok
    assert "Accessibility" in out.error
    assert "System Settings" in out.error


def test_read_screen_empty_but_trusted_is_generic_error(monkeypatch):
    monkeypatch.setattr("jarvis.tools.screen.Perception.elements", lambda self, app=None: [])
    monkeypatch.setattr("jarvis.tools.screen.Perception.screen_text", lambda self, path=None: "")
    monkeypatch.setattr(screen, "_ax_trusted", lambda: True)
    out = ReadScreenTool().run({})
    assert not out.ok
    assert "no AX elements" in out.error


def test_read_screen_formats_labelled_elements(monkeypatch):
    els = [
        {"role": "AXButton", "title": "Send", "value": "", "x": 100.0, "y": 200.0, "w": 60.0, "h": 24.0},
        {"role": "AXStaticText", "title": "", "value": "", "x": 0.0, "y": 0.0, "w": 0, "h": 0},
        {"role": "AXTextField", "title": "To", "value": "alice", "x": 10.0, "y": 20.0, "w": 200.0, "h": 22.0},
    ]
    monkeypatch.setattr("jarvis.tools.screen.Perception.elements", lambda self, app=None: els)
    out = ReadScreenTool().run({})
    assert out.ok
    assert "AXButton: Send @(100,200)" in out.output
    assert "AXTextField: To @(10,20)" in out.output


def test_read_screen_falls_back_to_ocr(monkeypatch):
    monkeypatch.setattr("jarvis.tools.screen.Perception.elements", lambda self, app=None: [])
    monkeypatch.setattr("jarvis.tools.screen.Perception.screen_text", lambda self, path=None: "OCR text here")
    out = ReadScreenTool().run({})
    assert out.ok and "OCR fallback" in out.output and "OCR text here" in out.output


def test_read_app_returns_parsed_content(monkeypatch):
    captured = {}

    def fake_elements(self, app=None):
        captured["app"] = app
        return [
            {"role": "AXStaticText", "title": "", "value": "How can I help you today?",
             "x": 50.0, "y": 80.0, "w": 300.0, "h": 20.0},
            {"role": "AXTextArea", "title": "Message", "value": "",
             "x": 50.0, "y": 400.0, "w": 600.0, "h": 40.0},
            {"role": "AXButton", "title": "Send", "value": "", "x": 660.0, "y": 400.0, "w": 60.0, "h": 40.0},
        ]

    monkeypatch.setattr("jarvis.tools.screen.Perception.elements", fake_elements)
    out = ReadAppTool().run({"app": "Claude"})
    assert out.ok
    assert captured["app"] == "Claude"            # read the NAMED app, not frontmost
    assert "How can I help you today?" in out.output   # readable text surfaced
    assert "AXButton: Send @(660,400)" in out.output   # element listing for actions
    assert out.meta["app"] == "Claude" and out.meta["count"] == 3


def test_read_app_requires_app_name():
    out = ReadAppTool().run({})
    assert not out.ok and "app" in out.error


def test_read_app_untrusted_gives_permission_error(monkeypatch):
    monkeypatch.setattr("jarvis.tools.screen.Perception.elements", lambda self, app=None: [])
    monkeypatch.setattr(screen, "_ax_trusted", lambda: False)
    out = ReadAppTool().run({"app": "Claude"})
    assert not out.ok and "Accessibility" in out.error


def test_read_app_not_running(monkeypatch):
    monkeypatch.setattr("jarvis.tools.screen.Perception.elements", lambda self, app=None: [])
    monkeypatch.setattr(screen, "_ax_trusted", lambda: True)
    out = ReadAppTool().run({"app": "Ghost"})
    assert not out.ok and "Ghost" in out.error


def test_click_element_untrusted_error(monkeypatch):
    monkeypatch.setattr("jarvis.tools.screen.Perception.click_label", lambda self, label, app=None: False)
    monkeypatch.setattr(screen, "_ax_trusted", lambda: False)
    out = ClickElementTool().run({"label": "Send"})
    assert not out.ok and "Accessibility" in out.error


def test_click_element_found(monkeypatch):
    monkeypatch.setattr("jarvis.tools.screen.Perception.click_label", lambda self, label, app=None: True)
    out = ClickElementTool().run({"label": "Send"})
    assert out.ok and "Send" in out.output


def test_type_into_calls_set_value(monkeypatch):
    captured = {}
    monkeypatch.setattr("jarvis.tools.screen.Perception.set_value",
                        lambda self, label, text, app=None: captured.update(label=label, text=text) or True)
    out = TypeIntoTool().run({"label": "To", "text": "bob@x.com"})
    assert out.ok and captured == {"label": "To", "text": "bob@x.com"}


# --------------------------------------------------------------------------- #
# browser_read.py — read the user's real browser via mocked osascript / AX
# --------------------------------------------------------------------------- #

def test_browser_read_risk_auto():
    assert BrowserReadTool().risk({}) is Risk.AUTO


def test_browser_read_chrome_returns_page_text(monkeypatch):
    raw = "Example Domain\n__URL__https://example.com/\n__TEXT__Example Domain\nMore info..."

    def fake_osascript(script):
        assert "Google Chrome" in script
        return True, raw

    monkeypatch.setattr(br, "_osascript", fake_osascript)
    out = BrowserReadTool().run({"browser": "chrome"})
    assert out.ok
    assert "Example Domain" in out.output
    assert "https://example.com/" in out.output
    assert "More info..." in out.output
    assert out.meta["url"] == "https://example.com/"
    assert out.meta["browser"] == "chrome"


def test_browser_read_safari_returns_page_text(monkeypatch):
    raw = "News\n__URL__https://news.test/\n__TEXT__Top story here"

    def fake_osascript(script):
        assert "Safari" in script
        return True, raw

    monkeypatch.setattr(br, "_osascript", fake_osascript)
    out = BrowserReadTool().run({"browser": "safari"})
    assert out.ok and "Top story here" in out.output and out.meta["browser"] == "safari"


def test_browser_read_truncates(monkeypatch):
    big = "x" * 5000
    raw = f"Big\n__URL__https://big.test/\n__TEXT__{big}"
    monkeypatch.setattr(br, "_osascript", lambda script: (True, raw))
    out = BrowserReadTool().run({"browser": "chrome", "max_chars": 100})
    assert out.ok
    assert out.output.count("x") == 100


def test_browser_read_no_window_falls_back_to_ax(monkeypatch):
    # AppleScript says no window, but the AX tree has page text -> use it.
    monkeypatch.setattr(br, "_osascript", lambda script: (True, "__NO_WINDOW__"))
    monkeypatch.setattr("jarvis.perception.Perception.elements",
                        lambda self, app=None: [{"role": "AXStaticText", "title": "",
                                                 "value": "Page via AX", "x": 1, "y": 1}])
    out = BrowserReadTool().run({"browser": "chrome"})
    assert out.ok and "Page via AX" in out.output and out.meta["source"] == "ax"


def test_browser_read_no_window_no_ax_errors(monkeypatch):
    monkeypatch.setattr(br, "_osascript", lambda script: (True, "__NO_WINDOW__"))
    monkeypatch.setattr("jarvis.perception.Perception.elements", lambda self, app=None: [])
    out = BrowserReadTool().run({"browser": "chrome"})
    assert not out.ok and "no open window" in out.error


def test_browser_read_applescript_blocked_errors(monkeypatch):
    monkeypatch.setattr(br, "_osascript", lambda script: (False, "not allowed assistive access"))
    monkeypatch.setattr("jarvis.perception.Perception.elements", lambda self, app=None: [])
    out = BrowserReadTool().run({"browser": "chrome"})
    assert not out.ok
    assert "Automation" in out.error


def test_browser_read_no_text_uses_ax_fallback(monkeypatch):
    # JS-from-Apple-Events off: title/URL present but empty body text.
    raw = "Some Page\n__URL__https://some.test/\n__TEXT__"
    monkeypatch.setattr(br, "_osascript", lambda script: (True, raw))
    monkeypatch.setattr("jarvis.perception.Perception.elements",
                        lambda self, app=None: [{"role": "AXStaticText", "title": "",
                                                 "value": "Body from AX", "x": 1, "y": 1}])
    out = BrowserReadTool().run({"browser": "chrome"})
    assert out.ok and "Body from AX" in out.output and "https://some.test/" in out.output


def test_browser_read_auto_prefers_running(monkeypatch):
    calls = []

    def fake_running(app_name):
        return app_name == "Safari"

    def fake_read_one(self, key, limit):
        calls.append(key)
        from jarvis.types import ToolResult
        return ToolResult(ok=True, output=f"read {key}", meta={"browser": key})

    monkeypatch.setattr(br, "_running", fake_running)
    monkeypatch.setattr(BrowserReadTool, "_read_one", fake_read_one)
    out = BrowserReadTool().run({"browser": "auto"})
    assert out.ok and calls == ["safari"]  # skipped Chrome (not running)
