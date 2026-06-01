from __future__ import annotations

from jarvis.tools.patch import ApplyPatchTool
from jarvis.types import Risk


def test_modify_single_hunk(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("line1\nline2\nline3\n")
    patch = (
        f"--- a/{p}\n"
        f"+++ b/{p}\n"
        "@@ -1,3 +1,3 @@\n"
        " line1\n"
        "-line2\n"
        "+LINE_TWO\n"
        " line3\n"
    )
    res = ApplyPatchTool().run({"patch": patch})
    assert res.ok, res.error
    assert p.read_text() == "line1\nLINE_TWO\nline3\n"


def test_multi_file_patch(tmp_path):
    f1 = tmp_path / "one.txt"
    f2 = tmp_path / "two.txt"
    f1.write_text("a\nb\n")
    f2.write_text("x\ny\n")
    patch = (
        f"--- a/{f1}\n"
        f"+++ b/{f1}\n"
        "@@ -1,2 +1,2 @@\n"
        " a\n"
        "-b\n"
        "+B\n"
        f"--- a/{f2}\n"
        f"+++ b/{f2}\n"
        "@@ -1,2 +1,2 @@\n"
        "-x\n"
        "+X\n"
        " y\n"
    )
    res = ApplyPatchTool().run({"patch": patch})
    assert res.ok, res.error
    assert f1.read_text() == "a\nB\n"
    assert f2.read_text() == "X\ny\n"


def test_create_new_file(tmp_path):
    p = tmp_path / "new.txt"
    patch = (
        "--- /dev/null\n"
        f"+++ b/{p}\n"
        "@@ -0,0 +1,2 @@\n"
        "+hello\n"
        "+world\n"
    )
    res = ApplyPatchTool().run({"patch": patch})
    assert res.ok, res.error
    assert p.read_text() == "hello\nworld\n"


def test_context_mismatch_leaves_file_untouched(tmp_path):
    p = tmp_path / "a.txt"
    original = "line1\nline2\nline3\n"
    p.write_text(original)
    patch = (
        f"--- a/{p}\n"
        f"+++ b/{p}\n"
        "@@ -1,3 +1,3 @@\n"
        " line1\n"
        "-NOPE\n"
        "+changed\n"
        " line3\n"
    )
    res = ApplyPatchTool().run({"patch": patch})
    assert not res.ok
    assert res.error
    assert p.read_text() == original


def test_risk_is_auto():
    assert ApplyPatchTool().risk({}) == Risk.AUTO
