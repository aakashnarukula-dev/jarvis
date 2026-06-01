from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Risk(str, Enum):
    """Risk tier of a tool action (see safety layer #6)."""

    AUTO = "auto"  # read-only / reversible -> run without asking
    ASK = "ask"    # irreversible / outward -> require human approval
    DENY = "deny"  # blocked outright by a deterministic pre-filter


@dataclass
class ToolResult:
    ok: bool
    output: str = ""
    error: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def as_text(self) -> str:
        if self.ok:
            return self.output
        return f"ERROR: {self.error or 'unknown error'}"


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]
