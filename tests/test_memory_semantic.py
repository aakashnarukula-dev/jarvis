from __future__ import annotations

from jarvis.config import Config
from jarvis.memory import Memory


class FakeEmbedder:
    """Deterministic concept vectors so cosine ranking is predictable."""

    def available(self) -> bool:
        return True

    def embed(self, text: str, query: bool = False):
        t = text.lower()
        if any(w in t for w in ("dark", "theme", "mode", "appearance")):
            return [1.0, 0.0, 0.0]
        if any(w in t for w in ("coffee", "drink", "beverage")):
            return [0.0, 1.0, 0.0]
        return [0.0, 0.0, 1.0]


class Unavailable:
    def available(self) -> bool:
        return False

    def embed(self, text, query: bool = False):
        return None


def _config(tmp_path):
    return Config(cheap_model="x", strong_model="x",
                  audit_log=tmp_path / "a.jsonl",
                  memory_db=tmp_path / "m.db", workspace=tmp_path)


def test_semantic_search_beats_keyword(tmp_path):
    mem = Memory(_config(tmp_path), embedder=FakeEmbedder())
    mem.add_fact("I like dark mode")
    mem.add_fact("I drink coffee every morning")

    # "theme preference" shares NO keywords with "I like dark mode" — only meaning.
    hits = mem.search("theme preference")
    assert "I like dark mode" in hits
    assert all("coffee" not in h for h in hits)


def test_keyword_only_misses_the_paraphrase(tmp_path):
    mem = Memory(_config(tmp_path))  # no embedder -> keyword
    mem.add_fact("I like dark mode")
    assert mem.search("theme preference") == []   # the gap vector memory closes


def test_falls_back_to_keyword_when_unavailable(tmp_path):
    mem = Memory(_config(tmp_path), embedder=Unavailable())
    mem.add_fact("I like dark mode")
    assert mem.search("dark mode") == ["I like dark mode"]   # keyword still works
