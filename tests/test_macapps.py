from __future__ import annotations

import subprocess
from dataclasses import dataclass

import pytest

from jarvis.tools import context, macapps
from jarvis.tools.context import (
    ActiveAppTool,
    ClipboardReadTool,
    ClipboardWriteTool,
)
from jarvis.tools.macapps import (
    CalendarEventTool,
    CreateNoteTool,
    NotificationTool,
    OpenAppTool,
    SendIMessageTool,
    _escape,
)
from jarvis.types import Risk


@dataclass
class FakeProc:
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""


class Capture:
    """Records calls to subprocess.run and returns a canned FakeProc."""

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
        """The osascript script text from the last call (argv after -e)."""
        argv = self.last["argv"]
        return argv[argv.index("-e") + 1]


@pytest.fixture
def cap(monkeypatch):
    c = Capture()
    monkeypatch.setattr(macapps.subprocess, "run", c)
    monkeypatch.setattr(context.subprocess, "run", c)
    return c


# ---- _escape ---------------------------------------------------------------

def test_escape_double_quotes_and_backslash():
    assert _escape('say "hi"') == 'say \\"hi\\"'
    assert _escape("a\\b") == "a\\\\b"


# ---- macapps tools ---------------------------------------------------------

def test_open_app(cap):
    res = OpenAppTool().run({"app": "Safari"})
    assert res.ok
    assert cap.last["argv"] == ["open", "-a", "Safari"]


def test_notify_builds_escaped_script(cap):
    res = NotificationTool().run({"title": 'My "App"', "message": 'hello "world"'})
    assert res.ok
    assert cap.last["argv"][0] == "osascript"
    assert 'display notification "hello \\"world\\""' in cap.script
    assert 'with title "My \\"App\\""' in cap.script


def test_create_note_includes_body_and_title(cap):
    res = CreateNoteTool().run({"title": "Groceries", "body": "milk & eggs"})
    assert res.ok
    assert "Notes" in cap.script
    assert "Groceries" in cap.script
    assert "milk & eggs" in cap.script


def test_calendar_event_includes_title(cap):
    res = CalendarEventTool().run({"title": 'Lunch "1on1"', "start": "1/1/2026 12:00"})
    assert res.ok
    assert "Calendar" in cap.script
    assert 'summary:"Lunch \\"1on1\\""' in cap.script


def test_send_imessage_includes_recipient_and_escaped_text(cap):
    res = SendIMessageTool().run({"to": "+15551234567", "text": 'hi "there"'})
    assert res.ok
    assert "Messages" in cap.script
    assert '"+15551234567"' in cap.script
    assert 'send "hi \\"there\\""' in cap.script


# ---- context tools ---------------------------------------------------------

def test_clipboard_read(cap):
    cap.proc = FakeProc(stdout="clipboard contents")
    res = ClipboardReadTool().run({})
    assert res.ok
    assert res.output == "clipboard contents"
    assert cap.last["argv"] == ["pbpaste"]


def test_clipboard_write_passes_text_via_stdin(cap):
    res = ClipboardWriteTool().run({"text": "copy me"})
    assert res.ok
    assert cap.last["argv"] == ["pbcopy"]
    assert cap.last["kwargs"].get("input") == "copy me"


def test_active_app(cap):
    cap.proc = FakeProc(stdout="Safari\n")
    res = ActiveAppTool().run({})
    assert res.ok
    assert res.output == "Safari"
    assert cap.last["argv"][0] == "osascript"
    assert "frontmost" in cap.script


# ---- risk tiers ------------------------------------------------------------

def test_risk_tiers():
    assert OpenAppTool().risk({}) == Risk.AUTO
    assert NotificationTool().risk({}) == Risk.AUTO
    assert CreateNoteTool().risk({}) == Risk.AUTO
    assert ClipboardReadTool().risk({}) == Risk.AUTO
    assert ClipboardWriteTool().risk({}) == Risk.AUTO
    assert ActiveAppTool().risk({}) == Risk.AUTO
    # outward / irreversible -> ASK
    assert CalendarEventTool().risk({}) == Risk.ASK
    assert SendIMessageTool().risk({}) == Risk.ASK


# ---- failure handling ------------------------------------------------------

def test_nonzero_return_yields_not_ok(cap):
    cap.proc = FakeProc(returncode=1, stderr="boom")
    res = NotificationTool().run({"title": "t", "message": "m"})
    assert not res.ok
    assert res.error == "boom"


def test_open_app_nonzero_return(cap):
    # exact `open -a` fails -> fuzzy match finds nothing for a junk name
    cap.proc = FakeProc(returncode=1, stderr="no app")
    res = OpenAppTool().run({"app": "Nope-zzz-not-a-real-app"})
    assert not res.ok
    assert "No installed application matching" in res.error


def test_send_imessage_nonzero_return(cap):
    cap.proc = FakeProc(returncode=1, stderr="not authorized")
    res = SendIMessageTool().run({"to": "x", "text": "y"})
    assert not res.ok
    assert res.error == "not authorized"


def test_exception_yields_not_ok(monkeypatch):
    def boom(*a, **k):
        raise OSError("subprocess unavailable")

    monkeypatch.setattr(macapps.subprocess, "run", boom)
    res = OpenAppTool().run({"app": "Safari"})
    assert not res.ok
    assert "subprocess unavailable" in res.error


def test_no_real_subprocess_run_module_level():
    # Sanity: the imported subprocess in the modules is the stdlib one,
    # ensuring our monkeypatch targets are correct.
    assert macapps.subprocess is subprocess
    assert context.subprocess is subprocess
