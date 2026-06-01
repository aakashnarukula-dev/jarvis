from __future__ import annotations

import re
import sqlite3
import time

from jarvis.config import Config

_TOKEN = re.compile(r"[a-z0-9]+")

_PLAYBOOK_SCHEMA = """
CREATE TABLE IF NOT EXISTS playbooks (
    id INTEGER PRIMARY KEY,
    ts REAL,
    task TEXT,
    summary TEXT,
    worked TEXT,
    failed TEXT,
    playbook TEXT
);
"""

_SKILL_SCHEMA = """
CREATE TABLE IF NOT EXISTS skills (
    name TEXT PRIMARY KEY,
    ts REAL,
    description TEXT,
    code TEXT,
    tags TEXT
);
"""

_REFLECT_SYSTEM = (
    "You review a completed task transcript. Reply with four short labelled "
    "sections and nothing else:\n"
    "SUMMARY: one sentence on what happened.\n"
    "WORKED: what helped, semicolon-separated.\n"
    "FAILED: what went wrong or wasted effort, semicolon-separated.\n"
    "PLAYBOOK: a reusable step-by-step recipe for next time."
)


def _tokens(text: str) -> set[str]:
    return set(_TOKEN.findall(text.lower()))


def _section(text: str, label: str) -> str:
    """Pull the body of a 'LABEL: ...' line out of an LLM reply."""
    pattern = re.compile(rf"^{label}\s*:\s*(.*)$", re.IGNORECASE | re.MULTILINE)
    m = pattern.search(text)
    return m.group(1).strip() if m else ""


class Reflection:
    """Self-critique store: turn finished tasks into reusable playbooks."""

    def __init__(self, config: Config, router) -> None:
        self.config = config
        self.router = router
        self.db = sqlite3.connect(str(config.memory_db), check_same_thread=False)
        self.db.executescript(_PLAYBOOK_SCHEMA)
        self.db.commit()

    def reflect(self, task: str, transcript: list[dict], outcome: str) -> dict:
        """Summarize a finished task and persist a reusable playbook."""
        rendered = "\n".join(
            f"{m.get('role', '?')}: {m.get('content', '')}" for m in transcript
        )
        prompt = (
            f"Task: {task}\nOutcome: {outcome}\n\nTranscript:\n{rendered}"
        )
        try:
            resp = self.router.chat(
                [
                    {"role": "system", "content": _REFLECT_SYSTEM},
                    {"role": "user", "content": prompt},
                ],
                hard=False,  # reflection is background bookkeeping -> cheap/local model
            )
            content = (resp or {}).get("content") or ""
        except Exception:  # noqa: BLE001 - reflection must never crash the agent
            content = ""

        if content.strip():
            result = {
                "summary": _section(content, "SUMMARY") or content.strip(),
                "worked": _section(content, "WORKED"),
                "failed": _section(content, "FAILED"),
                "playbook": _section(content, "PLAYBOOK") or content.strip(),
            }
        else:
            result = self._heuristic(task, transcript, outcome)

        self.db.execute(
            "INSERT INTO playbooks (ts, task, summary, worked, failed, playbook) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                time.time(), task, result["summary"],
                result["worked"], result["failed"], result["playbook"],
            ),
        )
        self.db.commit()
        return result

    def _heuristic(self, task: str, transcript: list[dict], outcome: str) -> dict:
        ok = outcome.lower() in {"success", "ok", "done", "passed"}
        worked = "completed the task" if ok else ""
        failed = "" if ok else f"outcome was '{outcome}'"
        return {
            "summary": f"Task '{task}' ended with outcome '{outcome}' "
                       f"over {len(transcript)} messages.",
            "worked": worked,
            "failed": failed,
            "playbook": f"For tasks like '{task}': reuse the prior approach "
                        f"and watch for the failure above." if not ok
                        else f"For tasks like '{task}': repeat the prior approach.",
        }

    def recall(self, task: str, k: int = 3) -> list[dict]:
        """Return stored playbooks ranked by task-token overlap, best first."""
        wanted = _tokens(task)
        if not wanted:
            return []
        rows = self.db.execute(
            "SELECT ts, task, summary, worked, failed, playbook "
            "FROM playbooks ORDER BY id DESC"
        ).fetchall()
        scored = []
        for ts, t, summary, worked, failed, playbook in rows:
            score = len(wanted & _tokens(t))
            if score:
                scored.append((score, ts, {
                    "task": t, "summary": summary, "worked": worked,
                    "failed": failed, "playbook": playbook,
                }))
        scored.sort(key=lambda r: (r[0], r[1]), reverse=True)
        return [item for _, _, item in scored[:k]]


class SkillLibrary:
    """Stores verified, reusable code snippets keyed by name."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.db = sqlite3.connect(str(config.memory_db), check_same_thread=False)
        self.db.executescript(_SKILL_SCHEMA)
        self.db.commit()

    def add_skill(self, name: str, description: str, code: str,
                  tags: str = "") -> bool:
        """Store a skill only if its code compiles; return success."""
        try:
            compile(code, name, "exec")
        except SyntaxError:
            return False
        self.db.execute(
            "INSERT INTO skills (name, ts, description, code, tags) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET "
            "ts=excluded.ts, description=excluded.description, "
            "code=excluded.code, tags=excluded.tags",
            (name, time.time(), description, code, tags),
        )
        self.db.commit()
        return True

    def find(self, query: str, k: int = 5) -> list[dict]:
        """Rank skills by token overlap across name/description/tags."""
        wanted = _tokens(query)
        if not wanted:
            return []
        rows = self.db.execute(
            "SELECT name, description, code, tags FROM skills"
        ).fetchall()
        scored = []
        for name, description, code, tags in rows:
            haystack = _tokens(f"{name} {description} {tags}")
            score = len(wanted & haystack)
            if score:
                scored.append((score, {
                    "name": name, "description": description,
                    "code": code, "tags": tags,
                }))
        scored.sort(key=lambda r: r[0], reverse=True)
        return [item for _, item in scored[:k]]

    def get(self, name: str) -> dict | None:
        row = self.db.execute(
            "SELECT name, description, code, tags FROM skills WHERE name = ?",
            (name,),
        ).fetchone()
        if not row:
            return None
        return {"name": row[0], "description": row[1],
                "code": row[2], "tags": row[3]}
