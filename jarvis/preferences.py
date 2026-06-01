from __future__ import annotations

import re
import sqlite3
import time

from jarvis.config import Config

_TOKEN = re.compile(r"[a-z0-9]+")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS prefs_learned (
    question TEXT PRIMARY KEY,
    answer TEXT,
    ts REAL
);
"""


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(text.lower()))


class Preferences:
    """Answer recurring clarifying questions from memory, else defer to asking.

    ``decide`` scores a new question against previously learned ones by keyword
    overlap; a hit at or above ``threshold`` returns the stored answer.
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self.db = sqlite3.connect(str(config.memory_db), check_same_thread=False)
        self.db.executescript(_SCHEMA)
        self.db.commit()

    def learn(self, question: str, answer: str) -> None:
        self.db.execute(
            "INSERT INTO prefs_learned (question, answer, ts) VALUES (?, ?, ?) "
            "ON CONFLICT(question) DO UPDATE SET "
            "answer=excluded.answer, ts=excluded.ts",
            (question, answer, time.time()),
        )
        self.db.commit()

    def decide(self, question: str,
               threshold: float = 0.6) -> tuple[str | None, float]:
        """Return (answer, score) if best overlap >= threshold, else (None, score)."""
        wanted = _tokens(question)
        if not wanted:
            return None, 0.0
        rows = self.db.execute(
            "SELECT question, answer FROM prefs_learned"
        ).fetchall()
        best_score = 0.0
        best_answer: str | None = None
        for stored_q, answer in rows:
            stored = _tokens(stored_q)
            if not stored:
                continue
            union = wanted | stored
            score = len(wanted & stored) / len(union) if union else 0.0
            if score > best_score:
                best_score = score
                best_answer = answer
        if best_answer is not None and best_score >= threshold:
            return best_answer, best_score
        return None, best_score

    def all(self) -> list[tuple[str, str]]:
        """Every learned (question, answer), newest first — for context injection."""
        return self.db.execute(
            "SELECT question, answer FROM prefs_learned ORDER BY ts DESC LIMIT 30"
        ).fetchall()
