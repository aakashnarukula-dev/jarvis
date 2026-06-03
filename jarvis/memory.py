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

# Characters FTS5's default tokenizer treats as query operators. We strip them
# from user queries so a raw question never becomes a malformed MATCH expression.
_FTS_SPECIAL = re.compile(r'[\"\'(){}\[\]:^*]')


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
        # FTS5 keyword index over messages — built idempotently and migrated
        # onto pre-existing databases. ``self.fts`` records whether the index is
        # usable so recall can fall back to LIKE when FTS5 isn't compiled in.
        self.fts = self._init_fts()

    def _init_fts(self) -> bool:
        """Create + backfill the messages FTS5 index; return False if unsupported.

        Idempotent: safe to call on every startup and on already-migrated dbs.
        We use an *external-content* (contentless-style) table keyed by the
        messages rowid and keep it in sync manually on insert, so the base
        ``messages`` table is never altered (backward-compatible migration).
        """
        try:
            self.db.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5("
                "content, role UNINDEXED, ts UNINDEXED, "
                "content_rowid='id')"
            )
            self.db.commit()
        except sqlite3.OperationalError:
            # FTS5 not available in this sqlite build -> degrade to LIKE search.
            return False
        self._backfill_fts()
        return True

    def _backfill_fts(self) -> None:
        """Insert any messages missing from the FTS index (idempotent migration)."""
        try:
            self.db.execute(
                "INSERT INTO messages_fts (rowid, content, role, ts) "
                "SELECT m.id, m.content, m.role, m.ts FROM messages m "
                "WHERE m.id NOT IN (SELECT rowid FROM messages_fts)"
            )
            self.db.commit()
        except sqlite3.OperationalError:
            # If the FTS table is somehow unusable, disable it rather than raise.
            self.fts = False

    def add_message(self, role: str, content: str) -> None:
        ts = time.time()
        cur = self.db.execute(
            "INSERT INTO messages (ts, role, content) VALUES (?, ?, ?)",
            (ts, role, content),
        )
        if self.fts:
            try:
                self.db.execute(
                    "INSERT INTO messages_fts (rowid, content, role, ts) "
                    "VALUES (?, ?, ?, ?)",
                    (cur.lastrowid, content, role, ts),
                )
            except sqlite3.OperationalError:
                self.fts = False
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

    def search_sessions(self, query: str, k: int = 8) -> list[dict]:
        """Cross-session keyword recall over past conversation turns.

        Returns up to ``k`` matching messages, **newest first**, each as
        ``{"ts", "role", "content"}``. Uses FTS5 for fast ranked keyword recall
        and falls back to a LIKE/substring scan when FTS5 is unavailable or the
        query degenerates to nothing index-able.
        """
        query = (query or "").strip()
        if not query:
            return []
        if self.fts:
            hits = self._fts_search_sessions(query, k)
            if hits is not None:
                return hits
        return self._like_search_sessions(query, k)

    def _fts_search_sessions(self, query: str, k: int) -> list[dict] | None:
        """FTS5 MATCH recall. Returns None on any FTS failure so we can fall back."""
        match = self._fts_query(query)
        if not match:
            return None
        try:
            rows = self.db.execute(
                "SELECT ts, role, content FROM messages_fts "
                "WHERE messages_fts MATCH ? ORDER BY rowid DESC LIMIT ?",
                (match, k),
            ).fetchall()
        except sqlite3.OperationalError:
            return None
        return [{"ts": ts, "role": role, "content": content}
                for ts, role, content in rows]

    @staticmethod
    def _fts_query(query: str) -> str:
        """Turn a free-text query into a safe FTS5 MATCH expression.

        Each alphanumeric token becomes a prefix term OR-joined, so the search
        is forgiving (any token may match) and never trips FTS5's operator
        syntax on punctuation/quotes in the raw query.
        """
        cleaned = _FTS_SPECIAL.sub(" ", query)
        tokens = _TOKEN.findall(cleaned.lower())
        if not tokens:
            return ""
        return " OR ".join(f"{tok}*" for tok in tokens)

    def _like_search_sessions(self, query: str, k: int) -> list[dict]:
        """Substring/keyword fallback (mirrors the FTS recall semantics)."""
        tokens = set(_TOKEN.findall(query.lower()))
        lowered_query = query.lower()
        rows = self.db.execute(
            "SELECT ts, role, content FROM messages ORDER BY id DESC"
        ).fetchall()
        out: list[dict] = []
        for ts, role, content in rows:
            low = (content or "").lower()
            if lowered_query in low or (tokens and any(t in low for t in tokens)):
                out.append({"ts": ts, "role": role, "content": content})
            if len(out) >= k:
                break
        return out
