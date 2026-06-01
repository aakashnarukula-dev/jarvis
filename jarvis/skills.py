from __future__ import annotations

from jarvis.config import Config
from jarvis.learning import SkillLibrary

_KEYS = ("name", "description", "code")


def _project(skill: dict) -> dict:
    return {key: skill.get(key, "") for key in _KEYS}


class SkillManager:
    """Thin wrapper over SkillLibrary for reusing and creating skills mid-task."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.library = SkillLibrary(config)

    def relevant(self, query: str, k: int = 3) -> list[dict]:
        """Return up to k skills relevant to query as {name, description, code}."""
        return [_project(s) for s in self.library.find(query, k=k)]

    def save(self, name: str, description: str, code: str) -> bool:
        """Compile-verify and store a skill; return whether it was stored."""
        return self.library.add_skill(name, description, code)

    def all(self) -> list[dict]:
        """Return every stored skill as {name, description, code}."""
        rows = self.library.db.execute(
            "SELECT name, description, code FROM skills ORDER BY name"
        ).fetchall()
        return [{"name": n, "description": d, "code": c} for n, d, c in rows]
