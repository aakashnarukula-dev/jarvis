from __future__ import annotations

import subprocess
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


class ClipboardReadTool(Tool):
    name = "clipboard_read"
    description = "Read the current text contents of the macOS clipboard."
    input_schema = {"type": "object", "properties": {}}

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            proc = subprocess.run(["pbpaste"], capture_output=True, text=True)
            if proc.returncode != 0:
                return ToolResult(
                    ok=False, error=(proc.stderr or "").strip() or "pbpaste failed"
                )
            return ToolResult(ok=True, output=proc.stdout)
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class ClipboardWriteTool(Tool):
    name = "clipboard_write"
    description = "Write text to the macOS clipboard."
    input_schema = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "Text to place on the clipboard."},
        },
        "required": ["text"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        text = args["text"]
        try:
            proc = subprocess.run(
                ["pbcopy"], input=text, capture_output=True, text=True
            )
            if proc.returncode != 0:
                return ToolResult(
                    ok=False, error=(proc.stderr or "").strip() or "pbcopy failed"
                )
            return ToolResult(ok=True, output=f"Copied {len(text)} chars to clipboard")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class ActiveAppTool(Tool):
    name = "active_app"
    description = "Return the name of the frontmost (active) macOS application."
    input_schema = {"type": "object", "properties": {}}

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        script = (
            'tell application "System Events" to '
            "get name of first application process whose frontmost is true"
        )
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
