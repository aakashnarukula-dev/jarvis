from __future__ import annotations

from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


class RememberTool(Tool):
    """Lets the agent store a durable fact or user preference (self-learning)."""

    name = "remember"
    description = ("Store a durable fact or user preference in long-term memory so it "
                   "is recalled in future tasks (e.g. 'prefers vanilla JS').")
    input_schema = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "The fact/preference to remember."},
            "kind": {"type": "string", "description": "Optional category, e.g. 'preference'."},
        },
        "required": ["text"],
    }

    def __init__(self, memory) -> None:
        self.memory = memory

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            self.memory.add_fact(args["text"], args.get("kind", "fact"))
            return ToolResult(ok=True, output="remembered")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class SaveSkillTool(Tool):
    """Lets the agent codify a reusable, compile-verified skill for later reuse."""

    name = "save_skill"
    description = ("Save a reusable Python skill (verified to compile) so future similar "
                   "tasks can reuse it instead of re-deriving the solution.")
    input_schema = {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "description": {"type": "string"},
            "code": {"type": "string", "description": "Python source for the skill."},
        },
        "required": ["name", "description", "code"],
    }

    def __init__(self, skills) -> None:
        self.skills = skills

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            ok = self.skills.save(args["name"], args["description"], args["code"])
            return ToolResult(ok=ok,
                              output="saved" if ok else "rejected: code did not compile")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))
