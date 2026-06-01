from __future__ import annotations

import subprocess
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


def _run_osascript(script: str) -> ToolResult:
    try:
        proc = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True
        )
        if proc.returncode != 0:
            return ToolResult(
                ok=False, error=(proc.stderr or "").strip() or "osascript failed"
            )
        return ToolResult(ok=True, output=(proc.stdout or "").strip())
    except Exception as e:
        return ToolResult(ok=False, error=str(e))


class RunAppleScriptTool(Tool):
    """Generic 'automate macOS' escape hatch — runs arbitrary AppleScript."""

    name = "applescript"
    description = (
        "Run arbitrary AppleScript to automate macOS (the equivalent of "
        "'Control your Mac'). Returns the script's output. Can drive virtually "
        "any scriptable app, so use with care."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "script": {
                "type": "string",
                "description": "AppleScript source to execute via osascript.",
            },
        },
        "required": ["script"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        return _run_osascript(args["script"])
