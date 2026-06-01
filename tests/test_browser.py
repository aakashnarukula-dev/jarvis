from __future__ import annotations

from jarvis.tools import browser
from jarvis.tools.browser import BrowserActionTool, BrowserNavigateTool
from jarvis.types import Risk


def test_risk_tiers():
    assert BrowserNavigateTool().risk({"url": "https://example.com"}) is Risk.AUTO
    assert BrowserActionTool().risk({"action": "click"}) is Risk.ASK


def _force_no_playwright(monkeypatch):
    # Simulate playwright being absent and reset cached singletons so the
    # lazy import is actually exercised.
    def boom():
        raise ImportError("No module named 'playwright'")

    monkeypatch.setattr(browser, "_import_sync_playwright", boom)
    monkeypatch.setattr(browser, "_page", None)
    monkeypatch.setattr(browser, "_context", None)
    monkeypatch.setattr(browser, "_playwright", None)


def test_open_without_playwright(monkeypatch):
    _force_no_playwright(monkeypatch)
    res = BrowserNavigateTool().run({"url": "https://example.com"})
    assert res.ok is False
    assert "playwright" in (res.error or "").lower()


def test_do_without_playwright(monkeypatch):
    _force_no_playwright(monkeypatch)
    res = BrowserActionTool().run({"action": "extract"})
    assert res.ok is False
    assert "playwright" in (res.error or "").lower()
    assert "pip install playwright" in (res.error or "")
