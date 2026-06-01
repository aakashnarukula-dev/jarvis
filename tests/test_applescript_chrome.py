from __future__ import annotations

import subprocess
from dataclasses import dataclass

import pytest

from jarvis.tools import applescript, chrome
from jarvis.tools.applescript import RunAppleScriptTool
from jarvis.tools.chrome import (
    ChromeActiveTabTool,
    ChromeListTabsTool,
    ChromeOpenTool,
    ChromeRunJSTool,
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
    monkeypatch.setattr(applescript.subprocess, "run", c)
    monkeypatch.setattr(chrome.subprocess, "run", c)
    return c


# ---- _escape ---------------------------------------------------------------

def test_escape_double_quotes_and_backslash():
    assert _escape('say "hi"') == 'say \\"hi\\"'
    assert _escape("a\\b") == "a\\\\b"


# ---- applescript -----------------------------------------------------------

def test_applescript_runs_given_script_and_returns_output(cap):
    cap.proc = FakeProc(stdout="42\n")
    res = RunAppleScriptTool().run({"script": "return 6 * 7"})
    assert res.ok
    assert res.output == "42"
    assert cap.last["argv"] == ["osascript", "-e", "return 6 * 7"]


def test_applescript_passes_script_verbatim(cap):
    # No escaping for the generic tool — the model supplies raw AppleScript.
    raw = 'tell application "Finder" to activate'
    RunAppleScriptTool().run({"script": raw})
    assert cap.script == raw


# ---- chrome_open -----------------------------------------------------------

def test_chrome_open_builds_escaped_url_script(cap):
    res = ChromeOpenTool().run({"url": 'https://e.com/?q="x"'})
    assert res.ok
    assert cap.last["argv"][0] == "osascript"
    assert "Google Chrome" in cap.script
    assert 'open location "https://e.com/?q=\\"x\\""' in cap.script
    assert "activate" in cap.script


def test_chrome_open_reports_url_when_no_output(cap):
    res = ChromeOpenTool().run({"url": "https://example.com"})
    assert res.ok
    assert res.output == "Opened https://example.com"


# ---- chrome_tabs -----------------------------------------------------------

def test_chrome_tabs_builds_tell_block(cap):
    cap.proc = FakeProc(stdout="Title | https://x.com")
    res = ChromeListTabsTool().run({})
    assert res.ok
    assert res.output == "Title | https://x.com"
    assert 'tell application "Google Chrome"' in cap.script
    assert "tabs of w" in cap.script
    assert "URL of t" in cap.script


# ---- chrome_active_tab -----------------------------------------------------

def test_chrome_active_tab_builds_tell_block(cap):
    cap.proc = FakeProc(stdout="Page | https://y.com")
    res = ChromeActiveTabTool().run({})
    assert res.ok
    assert res.output == "Page | https://y.com"
    assert 'tell application "Google Chrome"' in cap.script
    assert "active tab of front window" in cap.script


# ---- chrome_run_js ---------------------------------------------------------

def test_chrome_run_js_escapes_and_executes(cap):
    cap.proc = FakeProc(stdout="done")
    res = ChromeRunJSTool().run({"js": 'document.title + "!"'})
    assert res.ok
    assert res.output == "done"
    assert "execute active tab of front window javascript" in cap.script
    assert 'document.title + \\"!\\"' in cap.script


# ---- risk tiers ------------------------------------------------------------

def test_risk_tiers():
    # read-only -> AUTO
    assert ChromeListTabsTool().risk({}) == Risk.AUTO
    assert ChromeActiveTabTool().risk({}) == Risk.AUTO
    # automates / outward -> ASK
    assert RunAppleScriptTool().risk({}) == Risk.ASK
    assert ChromeOpenTool().risk({}) == Risk.ASK
    assert ChromeRunJSTool().risk({}) == Risk.ASK


# ---- failure handling ------------------------------------------------------

def test_applescript_nonzero_return_yields_not_ok(cap):
    cap.proc = FakeProc(returncode=1, stderr="syntax error")
    res = RunAppleScriptTool().run({"script": "bogus"})
    assert not res.ok
    assert res.error == "syntax error"


def test_chrome_open_nonzero_return_yields_not_ok(cap):
    cap.proc = FakeProc(returncode=1, stderr="not running")
    res = ChromeOpenTool().run({"url": "https://example.com"})
    assert not res.ok
    assert res.error == "not running"


def test_chrome_run_js_nonzero_return_yields_not_ok(cap):
    cap.proc = FakeProc(returncode=1, stderr="js disabled")
    res = ChromeRunJSTool().run({"js": "1"})
    assert not res.ok
    assert res.error == "js disabled"


def test_exception_yields_not_ok(monkeypatch):
    def boom(*a, **k):
        raise OSError("subprocess unavailable")

    monkeypatch.setattr(applescript.subprocess, "run", boom)
    res = RunAppleScriptTool().run({"script": "x"})
    assert not res.ok
    assert "subprocess unavailable" in res.error


def test_no_real_subprocess_run_module_level():
    # Sanity: the imported subprocess in the modules is the stdlib one,
    # ensuring our monkeypatch targets are correct.
    assert applescript.subprocess is subprocess
    assert chrome.subprocess is subprocess
