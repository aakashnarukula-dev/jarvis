from __future__ import annotations

import builtins
import subprocess
from dataclasses import dataclass

import pytest

from jarvis import perception
from jarvis.perception import Perception
from jarvis.tools import computer
from jarvis.tools.computer import (
    ClickTool,
    KeyPressTool,
    ScreenshotTool,
    TypeTextTool,
)
from jarvis.types import Risk


@dataclass
class FakeProc:
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""


class Capture:
    """Records subprocess.run calls and returns a canned FakeProc."""

    def __init__(self, proc: FakeProc | None = None):
        self.calls: list[dict] = []
        self.proc = proc or FakeProc()

    def __call__(self, argv, *args, **kwargs):
        self.calls.append({"argv": argv, "args": args, "kwargs": kwargs})
        return self.proc

    @property
    def last(self) -> dict:
        return self.calls[-1]

    @property
    def script(self) -> str:
        argv = self.last["argv"]
        return argv[argv.index("-e") + 1]


def _block_import(monkeypatch, *blocked: str) -> None:
    """Force the named top-level modules to raise ImportError on import."""
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        root = name.split(".")[0]
        if root in blocked:
            raise ImportError(f"blocked {name}")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)


# ---- ScreenshotTool --------------------------------------------------------

def test_screenshot_builds_screencapture_argv(monkeypatch):
    cap = Capture()
    monkeypatch.setattr(computer.subprocess, "run", cap)
    res = ScreenshotTool().run({"path": "/tmp/shot.png"})
    assert res.ok
    assert cap.last["argv"] == ["screencapture", "-x", "/tmp/shot.png"]
    assert res.output == "/tmp/shot.png"
    assert res.meta["path"] == "/tmp/shot.png"


def test_screenshot_default_path_is_png(monkeypatch):
    cap = Capture()
    monkeypatch.setattr(computer.subprocess, "run", cap)
    res = ScreenshotTool().run({})
    assert res.ok
    argv = cap.last["argv"]
    assert argv[0] == "screencapture"
    assert argv[1] == "-x"
    assert argv[2].endswith(".png")


def test_screenshot_nonzero_return(monkeypatch):
    cap = Capture(FakeProc(returncode=1, stderr="no permission"))
    monkeypatch.setattr(computer.subprocess, "run", cap)
    res = ScreenshotTool().run({"path": "/tmp/x.png"})
    assert not res.ok
    assert res.error == "no permission"


# ---- risk tiers ------------------------------------------------------------

def test_screenshot_risk_is_auto():
    assert ScreenshotTool().risk({}) == Risk.AUTO


def test_input_tools_risk_is_ask():
    assert ClickTool().risk({"x": 1, "y": 2}) == Risk.ASK
    assert TypeTextTool().risk({"text": "hi"}) == Risk.ASK
    assert KeyPressTool().risk({"keys": ["cmd", "c"]}) == Risk.ASK


# ---- pyautogui absent ------------------------------------------------------

def test_click_without_pyautogui_returns_helpful_error(monkeypatch):
    _block_import(monkeypatch, "pyautogui")
    res = ClickTool().run({"x": 10, "y": 20})
    assert not res.ok
    assert "pyautogui" in res.error
    assert "install" in res.error.lower()


def test_type_text_without_pyautogui_returns_helpful_error(monkeypatch):
    _block_import(monkeypatch, "pyautogui")
    res = TypeTextTool().run({"text": "hello"})
    assert not res.ok
    assert "pyautogui" in res.error


def test_key_press_without_pyautogui_returns_helpful_error(monkeypatch):
    _block_import(monkeypatch, "pyautogui")
    res = KeyPressTool().run({"keys": ["cmd", "s"]})
    assert not res.ok
    assert "pyautogui" in res.error


# ---- pyautogui present (fake) ----------------------------------------------

def test_click_invokes_pyautogui(monkeypatch):
    calls = {}

    def fake_loader():
        class Fake:
            @staticmethod
            def click(x, y):
                calls["click"] = (x, y)

        return Fake()

    monkeypatch.setattr(computer, "_pyautogui", fake_loader)
    res = ClickTool().run({"x": 5, "y": 7})
    assert res.ok
    assert calls["click"] == (5, 7)


def test_type_text_invokes_pyautogui(monkeypatch):
    calls = {}

    def fake_loader():
        class Fake:
            @staticmethod
            def typewrite(text):
                calls["typewrite"] = text

        return Fake()

    monkeypatch.setattr(computer, "_pyautogui", fake_loader)
    res = TypeTextTool().run({"text": "abc"})
    assert res.ok
    assert calls["typewrite"] == "abc"


def test_key_press_invokes_hotkey(monkeypatch):
    calls = {}

    def fake_loader():
        class Fake:
            @staticmethod
            def hotkey(*keys):
                calls["hotkey"] = keys

        return Fake()

    monkeypatch.setattr(computer, "_pyautogui", fake_loader)
    res = KeyPressTool().run({"keys": ["cmd", "c"]})
    assert res.ok
    assert calls["hotkey"] == ("cmd", "c")


# ---- Perception: active_app / front_window_title ---------------------------

def test_active_app_builds_osascript_and_parses(monkeypatch):
    cap = Capture(FakeProc(stdout="Safari\n"))
    monkeypatch.setattr(perception.subprocess, "run", cap)
    assert Perception().active_app() == "Safari"
    assert cap.last["argv"][0] == "osascript"
    assert "frontmost" in cap.script


def test_front_window_title_builds_osascript_and_parses(monkeypatch):
    cap = Capture(FakeProc(stdout="Inbox - Mail\n"))
    monkeypatch.setattr(perception.subprocess, "run", cap)
    assert Perception().front_window_title() == "Inbox - Mail"
    assert cap.last["argv"][0] == "osascript"
    assert "front window" in cap.script


def test_active_app_empty_on_failure(monkeypatch):
    cap = Capture(FakeProc(returncode=1, stderr="boom"))
    monkeypatch.setattr(perception.subprocess, "run", cap)
    assert Perception().active_app() == ""


def test_perception_empty_when_subprocess_raises(monkeypatch):
    def boom(*a, **k):
        raise OSError("no osascript")

    monkeypatch.setattr(perception.subprocess, "run", boom)
    assert Perception().active_app() == ""
    assert Perception().front_window_title() == ""


# ---- Perception: ax_tree (pyobjc absent) -----------------------------------

def test_ax_tree_graceful_without_pyobjc(monkeypatch):
    _block_import(monkeypatch, "ApplicationServices", "AppKit")
    tree = Perception().ax_tree()
    assert isinstance(tree, list)
    # Degrades to a single note element pointing at the vision fallback.
    assert len(tree) == 1
    assert tree[0]["role"] == "_note"
    assert "pyobjc" in tree[0]["value"]


def test_screen_text_empty_without_vision(monkeypatch):
    _block_import(monkeypatch, "Vision", "Quartz")
    assert Perception().screen_text() == ""


# ---- sanity ----------------------------------------------------------------

def test_modules_use_stdlib_subprocess():
    assert computer.subprocess is subprocess
    assert perception.subprocess is subprocess
