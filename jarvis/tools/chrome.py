from __future__ import annotations

import subprocess
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


def _escape(s: str) -> str:
    """Escape backslashes and double-quotes for safe embedding in AppleScript."""
    return s.replace("\\", "\\\\").replace('"', '\\"')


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


class ChromeListTabsTool(Tool):
    name = "chrome_tabs"
    description = "List the title and URL of every open tab across all Google Chrome windows."
    input_schema = {"type": "object", "properties": {}}

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        script = (
            'tell application "Google Chrome"\n'
            "set out to \"\"\n"
            "repeat with w in windows\n"
            "repeat with t in tabs of w\n"
            'set out to out & (title of t) & " | " & (URL of t) & linefeed\n'
            "end repeat\n"
            "end repeat\n"
            "return out\n"
            "end tell"
        )
        return _run_osascript(script)


class ChromeOpenTool(Tool):
    name = "chrome_open"
    description = "Open a URL in a new Google Chrome tab and bring Chrome to the front."
    input_schema = {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "URL to open, e.g. 'https://example.com'."},
        },
        "required": ["url"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        url = _escape(args["url"])
        script = (
            'tell application "Google Chrome"\n'
            f'open location "{url}"\n'
            "activate\n"
            "end tell"
        )
        result = _run_osascript(script)
        if result.ok and not result.output:
            return ToolResult(ok=True, output=f"Opened {args['url']}")
        return result


class ChromeActiveTabTool(Tool):
    name = "chrome_active_tab"
    description = "Get the title and URL of the active tab in the front Google Chrome window."
    input_schema = {"type": "object", "properties": {}}

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        script = (
            'tell application "Google Chrome"\n'
            "set t to active tab of front window\n"
            'return (title of t) & " | " & (URL of t)\n'
            "end tell"
        )
        return _run_osascript(script)


class ChromeRunJSTool(Tool):
    name = "chrome_run_js"
    description = (
        "Execute JavaScript in Google Chrome's active tab and return the result. "
        "Requires 'Allow JavaScript from Apple Events' to be enabled in Chrome's "
        "View > Developer menu."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "js": {"type": "string", "description": "JavaScript source to evaluate in the active tab."},
        },
        "required": ["js"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        js = _escape(args["js"])
        script = (
            'tell application "Google Chrome"\n'
            f'execute active tab of front window javascript "{js}"\n'
            "end tell"
        )
        return _run_osascript(script)
