from __future__ import annotations

import math
import os


class Embedder:
    """Local text embeddings via Ollama (free, private).

    Degrades gracefully: if Ollama or the embed model isn't available, ``embed``
    returns None and ``available`` is False, so memory falls back to keyword search.
    Pull the model once with:  ``ollama pull nomic-embed-text``
    """

    def __init__(self, model: str | None = None, url: str | None = None) -> None:
        self.model = model or os.environ.get("JARVIS_EMBED_MODEL", "nomic-embed-text")
        self.url = (url or os.environ.get("JARVIS_OLLAMA_URL",
                                          "http://127.0.0.1:11434")).rstrip("/")
        self._available: bool | None = None

    def available(self) -> bool:
        if self._available is None:
            self._available = self.embed("ping") is not None
        return self._available

    def embed(self, text: str, query: bool = False) -> list[float] | None:
        # nomic-embed models are trained with retrieval task prefixes; using them
        # is what makes query<->document matching actually work.
        if "nomic" in self.model.lower():
            text = ("search_query: " if query else "search_document: ") + text
        try:
            import httpx

            resp = httpx.post(
                f"{self.url}/api/embeddings",
                json={"model": self.model, "prompt": text},
                timeout=20.0,
            )
            resp.raise_for_status()
            vec = resp.json().get("embedding")
            return vec if vec else None
        except Exception:
            return None


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)
