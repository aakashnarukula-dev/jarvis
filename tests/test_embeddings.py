from __future__ import annotations

from types import SimpleNamespace

from jarvis.embeddings import Embedder, cosine


def test_cosine_basic():
    assert cosine([1, 0, 0], [1, 0, 0]) == 1.0
    assert cosine([1, 0], [0, 1]) == 0.0
    assert cosine([1, 2, 3], [1, 2]) == 0.0     # length mismatch
    assert cosine([0, 0], [1, 1]) == 0.0        # zero vector


def test_embedder_success(monkeypatch):
    def fake_post(url, json=None, timeout=None):
        return SimpleNamespace(raise_for_status=lambda: None,
                               json=lambda: {"embedding": [0.1, 0.2, 0.3]})
    monkeypatch.setattr("httpx.post", fake_post)
    emb = Embedder()
    assert emb.embed("hello") == [0.1, 0.2, 0.3]
    assert emb.available() is True


def test_embedder_unavailable(monkeypatch):
    def boom(*a, **k):
        raise ConnectionError("no ollama")
    monkeypatch.setattr("httpx.post", boom)
    emb = Embedder()
    assert emb.embed("hello") is None
    assert emb.available() is False
