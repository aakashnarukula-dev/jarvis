from __future__ import annotations

import re
import sqlite3
import time

from jarvis.config import Config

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
CREATE TABLE IF NOT EXISTS prefs (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""

_TOKEN = re.compile(r"[a-z0-9]+")


class Memory:
    """SQLite-backed keyword memory (Spec-1; vector store comes later).

    Stores chat messages, free-form facts, and key/value preferences in a
    single on-disk database located at ``config.memory_db``.
    """

    def __init__(self, config: Config) -> None:
        self.config = config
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
        self.db.execute(
            "INSERT INTO facts (ts, kind, text) VALUES (?, ?, ?)",
            (time.time(), kind, text),
        )
        self.db.commit()

    def search(self, query: str, k: int = 5) -> list[str]:
        """Rank facts by distinct query-token substring matches in their text.

        Ties broken by recency. Zero-match facts are dropped. Best k first.
        """
        tokens = set(_TOKEN.findall(query.lower()))
        if not tokens:
            return []
        rows = self.db.execute(
            "SELECT ts, text FROM facts ORDER BY id DESC"
        ).fetchall()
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
