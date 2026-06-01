from __future__ import annotations

import subprocess
from dataclasses import dataclass

import pytest

from jarvis.tools import notes
from jarvis.tools.notes import (
    NotesAppendTool,
    NotesListTool,
    NotesReadTool,
    NotesSearchTool,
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
    monkeypatch.setattr(notes.subprocess, "run", c)
    return c


# ---- _escape ---------------------------------------------------------------

def test_escape_double_quotes_and_backslash():
    assert _escape('say "hi"') == 'say \\"hi\\"'
    assert _escape("a\\b") == "a\\\\b"


# ---- notes_list ------------------------------------------------------------

def test_list_targets_notes_app(cap):
    cap.proc = FakeProc(stdout="Groceries, Trip plan, Ideas")
    res = NotesListTool().run({})
    assert res.ok
    assert cap.last["argv"][0] == "osascript"
    assert "Notes" in cap.script
    assert res.meta["titles"] == ["Groceries", "Trip plan", "Ideas"]


def test_list_respects_limit(cap):
    cap.proc = FakeProc(stdout="a, b, c, d")
    res = NotesListTool().run({"limit": 2})
    assert res.ok
    assert res.meta["titles"] == ["a", "b"]
    assert res.output == "a\nb"


# ---- notes_read ------------------------------------------------------------

def test_read_returns_fake_body(cap):
    cap.proc = FakeProc(stdout="milk\neggs\nbread")
    res = NotesReadTool().run({"title": 'Groceries "list"'})
    assert res.ok
    assert res.output == "milk\neggs\nbread"
    assert "Notes" in cap.script
    assert 'name is "Groceries \\"list\\""' in cap.script


# ---- notes_search ----------------------------------------------------------

def test_search_parses_output_into_list(cap):
    cap.proc = FakeProc(stdout="Groceries, Shopping")
    res = NotesSearchTool().run({"query": 'milk "x"'})
    assert res.ok
    assert "Notes" in cap.script
    assert 'contains "milk \\"x\\""' in cap.script
    assert res.meta["titles"] == ["Groceries", "Shopping"]


def test_search_empty_output_is_empty_list(cap):
    cap.proc = FakeProc(stdout="")
    res = NotesSearchTool().run({"query": "nope"})
    assert res.ok
    assert res.meta["titles"] == []


# ---- notes_append ----------------------------------------------------------

def test_append_targets_named_note_and_escapes(cap):
    res = NotesAppendTool().run({"title": 'Diary "1"', "text": 'add "this"'})
    assert res.ok
    assert "Notes" in cap.script
    assert 'name is "Diary \\"1\\""' in cap.script
    assert 'add \\"this\\"' in cap.script


def test_append_handles_missing_note_branch(cap):
    res = NotesAppendTool().run({"title": "New", "text": "first line"})
    assert res.ok
    # create-if-missing path is present in the script
    assert "make new note" in cap.script
    assert 'name:"New"' in cap.script


# ---- risk tiers ------------------------------------------------------------

def test_risk_tiers():
    assert NotesListTool().risk({}) == Risk.AUTO
    assert NotesReadTool().risk({}) == Risk.AUTO
    assert NotesSearchTool().risk({}) == Risk.AUTO
    # modifies user data -> ASK
    assert NotesAppendTool().risk({}) == Risk.ASK


# ---- failure handling ------------------------------------------------------

def test_list_nonzero_return_yields_not_ok(cap):
    cap.proc = FakeProc(returncode=1, stderr="boom")
    res = NotesListTool().run({})
    assert not res.ok
    assert res.error == "boom"


def test_read_nonzero_return_yields_not_ok(cap):
    cap.proc = FakeProc(returncode=1, stderr="no such note")
    res = NotesReadTool().run({"title": "Missing"})
    assert not res.ok
    assert res.error == "no such note"


def test_append_nonzero_return_yields_not_ok(cap):
    cap.proc = FakeProc(returncode=1, stderr="denied")
    res = NotesAppendTool().run({"title": "t", "text": "x"})
    assert not res.ok
    assert res.error == "denied"


def test_exception_yields_not_ok(monkeypatch):
    def boom(*a, **k):
        raise OSError("subprocess unavailable")

    monkeypatch.setattr(notes.subprocess, "run", boom)
    res = NotesListTool().run({})
    assert not res.ok
    assert "subprocess unavailable" in res.error


def test_module_subprocess_is_stdlib():
    assert notes.subprocess is subprocess
