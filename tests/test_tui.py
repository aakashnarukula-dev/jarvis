from __future__ import annotations

from rich.text import Text

from jarvis.tui import _args_preview, _diff_renderable, _truncate, format_event


def test_args_preview_truncates_big_content():
    out = _args_preview({"path": "a.py", "content": "x" * 100})
    assert "path=a.py" in out
    assert "content=<100 chars>" in out


def test_diff_write_file_shows_added_lines():
    txt = _diff_renderable("write_file", {"content": "line1\nline2"})
    assert txt is not None
    assert "+ line1" in txt.plain and "+ line2" in txt.plain


def test_diff_edit_file_shows_old_and_new():
    txt = _diff_renderable("edit_file", {"old": "foo", "new": "bar"})
    assert "- foo" in txt.plain and "+ bar" in txt.plain


def test_diff_none_for_non_file_tool():
    assert _diff_renderable("shell", {"command": "ls"}) is None


def test_truncate_caps_lines():
    out = _truncate("\n".join(str(i) for i in range(20)), 5)
    assert "+15 lines" in out


def test_format_tool_result_ok_and_bad():
    ok = format_event({"type": "tool_result", "ok": True, "output": "done"})
    assert isinstance(ok, Text) and "✓" in ok.plain
    bad = format_event({"type": "tool_result", "ok": False, "blocked": True,
                        "output": "nope"})
    assert "✗" in bad.plain
