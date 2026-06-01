from __future__ import annotations

import pytest

from jarvis.config import Config
from jarvis.skills import SkillManager


@pytest.fixture
def manager(tmp_path):
    return SkillManager(Config(memory_db=tmp_path / "memory.db"))


def test_save_good_skill_is_retrievable(manager):
    code = "def slugify(text):\n    return text.lower().replace(' ', '-')\n"
    assert manager.save("slugify", "turn a string into a url slug", code) is True

    hits = manager.relevant("slug url string", k=3)
    assert any(h["name"] == "slugify" for h in hits)
    hit = next(h for h in hits if h["name"] == "slugify")
    assert set(hit) == {"name", "description", "code"}
    assert hit["code"] == code


def test_invalid_skill_not_saved(manager):
    assert manager.save("broken", "missing colon", "def oops(\n") is False
    assert manager.all() == []
    assert manager.relevant("oops", k=3) == []


def test_relevant_empty_for_unrelated_query(manager):
    manager.save("slugify", "turn a string into a url slug", "x = 1\n")
    assert manager.relevant("photosynthesis chlorophyll", k=3) == []


def test_all_lists_saved_skills(manager):
    manager.save("alpha", "first skill", "a = 1\n")
    manager.save("beta", "second skill", "b = 2\n")

    names = [s["name"] for s in manager.all()]
    assert names == ["alpha", "beta"]
    assert all(set(s) == {"name", "description", "code"} for s in manager.all())
