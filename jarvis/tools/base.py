from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from jarvis.types import Risk, ToolResult


class Tool(ABC):
    """A capability the agent can invoke.

    Subclasses set ``name``, ``description``, ``input_schema`` (JSON Schema of
    the args object) and implement ``run``. Override ``risk`` to gate the
    action; default is AUTO (read-only / reversible).
    """

    name: str = ""
    description: str = ""
    input_schema: dict[str, Any] = {"type": "object", "properties": {}}

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    @abstractmethod
    def run(self, args: dict[str, Any]) -> ToolResult: ...

    def spec(self) -> dict[str, Any]:
        """OpenAI/LiteLLM function-calling schema for this tool."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema,
            },
        }


class ToolBus:
    """Registry of tools. The agent loop discovers tools through here."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> "ToolBus":
        if not tool.name:
            raise ValueError(f"{tool!r} has no name")
        self._tools[tool.name] = tool
        return self

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def specs(self) -> list[dict[str, Any]]:
        return [t.spec() for t in self._tools.values()]
