from __future__ import annotations

from jarvis.skillpack import (
    UseSkillTool,
    load_skillpacks,
    skillpack_summaries,
)

SAMPLE = """---
name: mypack
description: do a useful thing
---
# My Pack

Step 1: do the thing.
Step 2: profit.
"""


def _write_pack(root, name, text):
    d = root / name
    d.mkdir()
    (d / "SKILL.md").write_text(text, encoding="utf-8")
    return d


def test_load_skillpacks_parses_pack(tmp_path):
    _write_pack(tmp_path, "mypack", SAMPLE)
    packs = load_skillpacks(tmp_path)
    assert len(packs) == 1
    pack = packs[0]
    assert set(pack) == {"name", "description", "path", "body"}
    assert pack["name"] == "mypack"
    assert pack["description"] == "do a useful thing"
    assert pack["body"].startswith("# My Pack")
    assert "Step 2: profit." in pack["body"]
    assert pack["path"].endswith("mypack/SKILL.md")


def test_use_skill_returns_body(tmp_path):
    _write_pack(tmp_path, "mypack", SAMPLE)
    res = UseSkillTool(directory=tmp_path).run({"name": "mypack"})
    assert res.ok
    assert "Step 1: do the thing." in res.output
    assert res.output == load_skillpacks(tmp_path)[0]["body"]


def test_use_skill_unknown_is_not_ok(tmp_path):
    _write_pack(tmp_path, "mypack", SAMPLE)
    res = UseSkillTool(directory=tmp_path).run({"name": "nope"})
    assert not res.ok
    assert res.error


def test_malformed_pack_is_skipped(tmp_path):
    _write_pack(tmp_path, "good", SAMPLE)
    _write_pack(tmp_path, "bad", "no frontmatter here, just text\n")
    _write_pack(tmp_path, "unterminated", "---\nname: x\nstill open frontmatter\n")
    names = {p["name"] for p in load_skillpacks(tmp_path)}
    assert names == {"mypack"}


def test_missing_dir_returns_empty(tmp_path):
    assert load_skillpacks(tmp_path / "does_not_exist") == []


def test_skillpack_summaries(tmp_path):
    _write_pack(tmp_path, "mypack", SAMPLE)
    _write_pack(
        tmp_path,
        "other",
        "---\nname: other\ndescription: another skill\n---\nbody\n",
    )
    summary = skillpack_summaries(tmp_path)
    lines = summary.splitlines()
    assert "mypack: do a useful thing" in lines
    assert "other: another skill" in lines
