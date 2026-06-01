from __future__ import annotations

from jarvis.tools.code import PythonTool
from jarvis.tools.files import (
    EditFileTool,
    ListDirTool,
    ReadFileTool,
    WriteFileTool,
)
from jarvis.tools.shell import ShellTool
from jarvis.types import Risk


def test_write_read_round_trip(tmp_path):
    p = tmp_path / "sub" / "hello.txt"
    res = WriteFileTool().run({"path": str(p), "content": "hello world"})
    assert res.ok
    assert p.read_text() == "hello world"

    res = ReadFileTool().run({"path": str(p)})
    assert res.ok
    assert res.output == "hello world"


def test_edit_round_trip(tmp_path):
    p = tmp_path / "f.txt"
    p.write_text("foo bar baz")
    res = EditFileTool().run({"path": str(p), "old": "bar", "new": "QUX"})
    assert res.ok
    assert p.read_text() == "foo QUX baz"


def test_edit_missing_old(tmp_path):
    p = tmp_path / "f.txt"
    p.write_text("foo bar")
    res = EditFileTool().run({"path": str(p), "old": "nope", "new": "x"})
    assert not res.ok
    assert res.error
    assert p.read_text() == "foo bar"


def test_edit_non_unique_old(tmp_path):
    p = tmp_path / "f.txt"
    p.write_text("a a a")
    res = EditFileTool().run({"path": str(p), "old": "a", "new": "b"})
    assert not res.ok
    assert "unique" in res.error


def test_list_dir(tmp_path):
    (tmp_path / "file.txt").write_text("x")
    (tmp_path / "adir").mkdir()
    res = ListDirTool().run({"path": str(tmp_path)})
    assert res.ok
    lines = res.output.splitlines()
    assert "file.txt" in lines
    assert "adir/" in lines


def test_read_missing_file(tmp_path):
    res = ReadFileTool().run({"path": str(tmp_path / "missing.txt")})
    assert not res.ok
    assert res.error


def test_shell_echo(tmp_path):
    res = ShellTool(cwd=str(tmp_path)).run({"command": "echo hi"})
    assert res.ok
    assert res.output.strip() == "hi"


def test_shell_nonzero_exit(tmp_path):
    res = ShellTool(cwd=str(tmp_path)).run({"command": "exit 3"})
    assert not res.ok


def test_run_python():
    res = PythonTool().run({"code": "print(2+2)"})
    assert res.ok
    assert res.output.strip() == "4"


def test_run_python_error():
    res = PythonTool().run({"code": "raise ValueError('boom')"})
    assert not res.ok
    assert "boom" in res.output


def test_risk_levels():
    assert ShellTool().risk({}) == Risk.ASK
    assert PythonTool().risk({}) == Risk.ASK
    assert ReadFileTool().risk({}) == Risk.AUTO
    assert WriteFileTool().risk({}) == Risk.AUTO
    assert EditFileTool().risk({}) == Risk.AUTO
    assert ListDirTool().risk({}) == Risk.AUTO
