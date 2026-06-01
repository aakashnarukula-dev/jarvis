from __future__ import annotations

import pytest

from jarvis.config import Config
from jarvis.memory import Memory


@pytest.fixture
def mem(tmp_path):
    config = Config(memory_db=tmp_path / "memory.db")
    return Memory(config)


def test_recent_returns_last_two_oldest_to_newest(mem):
    mem.add_message("user", "first")
    mem.add_message("assistant", "second")
    mem.add_message("user", "third")
    assert mem.recent(2) == [
        {"role": "assistant", "content": "second"},
        {"role": "user", "content": "third"},
    ]


def test_search_matches_relevant_and_excludes_others(mem):
    mem.add_fact("the user prefers dark mode in the editor")
    mem.add_fact("the capital of France is Paris")
    mem.add_fact("favorite programming language is python")

    results = mem.search("dark mode editor")
    assert results == ["the user prefers dark mode in the editor"]

    assert mem.search("nonexistent zzz") == []


def test_search_ranks_more_matches_first(mem):
    mem.add_fact("python is great")
    mem.add_fact("python tooling and python testing with python")

    results = mem.search("python tooling testing", k=2)
    assert results[0] == "python tooling and python testing with python"


def test_set_pref_get_pref_roundtrip_and_overwrite(mem):
    mem.set_pref("theme", "dark")
    assert mem.get_pref("theme") == "dark"

    mem.set_pref("theme", "light")
    assert mem.get_pref("theme") == "light"


def test_get_pref_missing_returns_none(mem):
    assert mem.get_pref("does_not_exist") is None
