from __future__ import annotations

import json
import os
import re
import sqlite3
import time

from jarvis.config import Config
from jarvis.embeddings import cosine

_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    ts REAL,
    role TEXT,
    content TEXT
);
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY,
    ts REAL,
    kind TEXT,
    text TEXT
);
CREATE TABLE IF NOT EXISTS fact_vectors (
    fact_id INTEGER PRIMARY KEY,
    vec TEXT
);
CREATE TABLE IF NOT EXISTS prefs (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""

_TOKEN = re.compile(r"[a-z0-9]+")
_MIN_SIM = float(os.environ.get("JARVIS_EMBED_MIN_SIM", "0.55"))


class Memory:
    """SQLite-backed memory: chat history, facts, and key/value preferences.

    Fact recall is **semantic** when an ``embedder`` is supplied and available
    (meaning-based, so "theme preference" finds "I like dark mode"), and falls
    back to keyword matching otherwise.
    """

    def __init__(self, config: Config, embedder=None) -> None:
        self.config = config
        self.embedder = embedder
        self.db = sqlite3.connect(str(config.memory_db), check_same_thread=False)
        self.db.executescript(_SCHEMA)
        self.db.commit()

    def add_message(self, role: str, content: str) -> None:
        self.db.execute(
            "INSERT INTO messages (ts, role, content) VALUES (?, ?, ?)",
            (time.time(), role, content),
        )
        self.db.commit()

    def recent(self, n: int = 20) -> list[dict]:
        """Return the last ``n`` messages, oldest -> newest."""
        rows = self.db.execute(
            "SELECT role, content FROM messages ORDER BY id DESC LIMIT ?", (n,)
        ).fetchall()
        return [{"role": r, "content": c} for r, c in reversed(rows)]

    def add_fact(self, text: str, kind: str = "fact") -> None:
        # Staleness/conflict handling: if a near-duplicate fact already exists,
        # UPDATE it in place instead of piling up stale/contradictory copies.
        vec = None
        if self.embedder is not None and self.embedder.available():
            vec = self.embedder.embed(text)
        dup_id = self._find_similar_fact(text, vec)
        if dup_id is not None:
            self.db.execute("UPDATE facts SET text = ?, ts = ? WHERE id = ?",
                            (text, time.time(), dup_id))
            self.db.commit()
            fact_id = dup_id
        else:
            cur = self.db.execute(
                "INSERT INTO facts (ts, kind, text) VALUES (?, ?, ?)",
                (time.time(), kind, text),
            )
            fact_id = cur.lastrowid
            self.db.commit()
        if vec:
            self.db.execute(
                "INSERT OR REPLACE INTO fact_vectors (fact_id, vec) VALUES (?, ?)",
                (fact_id, json.dumps(vec)),
            )
            self.db.commit()

    def _find_similar_fact(self, text: str, vec) -> int | None:
        row = self.db.execute(
            "SELECT id FROM facts WHERE lower(text) = lower(?) ORDER BY id DESC LIMIT 1",
            (text,),
        ).fetchone()
        if row:
            return row[0]
        if vec:
            rows = self.db.execute(
                "SELECT f.id, v.vec FROM facts f JOIN fact_vectors v ON f.id = v.fact_id"
            ).fetchall()
            best_id, best = None, 0.0
            for fid, vec_json in rows:
                try:
                    s = cosine(vec, json.loads(vec_json))
                except (ValueError, TypeError):
                    continue
                if s > best:
                    best, best_id = s, fid
            if best >= 0.93:
                return best_id
        return None

    def search(self, query: str, k: int = 5) -> list[str]:
        """Best-matching facts for ``query`` (semantic if available, else keyword)."""
        if self.embedder is not None and self.embedder.available():
            hits = self._semantic_search(query, k)
            if hits:
                return hits
        return self._keyword_search(query, k)

    def _semantic_search(self, query: str, k: int) -> list[str]:
        qv = self.embedder.embed(query, query=True)
        if not qv:
            return []
        rows = self.db.execute(
            "SELECT f.text, v.vec FROM facts f "
            "JOIN fact_vectors v ON f.id = v.fact_id"
        ).fetchall()
        scored = []
        for text, vec_json in rows:
            try:
                vec = json.loads(vec_json)
            except (ValueError, TypeError):
                continue
            scored.append((cosine(qv, vec), text))
        scored.sort(key=lambda r: r[0], reverse=True)
        return [text for sim, text in scored[:k] if sim >= _MIN_SIM]

    def _keyword_search(self, query: str, k: int) -> list[str]:
        tokens = set(_TOKEN.findall(query.lower()))
        if not tokens:
            return []
        rows = self.db.execute("SELECT ts, text FROM facts ORDER BY id DESC").fetchall()
        scored = []
        for ts, text in rows:
            lowered = text.lower()
            score = sum(1 for tok in tokens if tok in lowered)
            if score:
                scored.append((score, ts, text))
        scored.sort(key=lambda r: (r[0], r[1]), reverse=True)
        return [text for _, _, text in scored[:k]]

    def set_pref(self, key: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO prefs (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.db.commit()

    def get_pref(self, key: str) -> str | None:
        row = self.db.execute(
            "SELECT value FROM prefs WHERE key = ?", (key,)
        ).fetchone()
        return row[0] if row else None
