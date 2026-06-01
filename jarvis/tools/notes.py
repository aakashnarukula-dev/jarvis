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


def _lines(output: str) -> list[str]:
    """Split osascript list output (comma- or newline-separated) into items."""
    if not output:
        return []
    raw = output.replace("\n", ",").split(",")
    return [item.strip() for item in raw if item.strip()]


class NotesListTool(Tool):
    name = "notes_list"
    description = "List titles of notes in the macOS Notes app (newest first)."
    input_schema = {
        "type": "object",
        "properties": {
            "limit": {
                "type": "integer",
                "description": "Optional max number of titles to return.",
            },
        },
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        script = 'tell application "Notes" to get name of notes'
        result = _run_osascript(script)
        if not result.ok:
            return result
        titles = _lines(result.output)
        limit = args.get("limit")
        if isinstance(limit, int) and limit >= 0:
            titles = titles[:limit]
        return ToolResult(ok=True, output="\n".join(titles), meta={"titles": titles})


class NotesReadTool(Tool):
    name = "notes_read"
    description = "Read the plaintext body of the note whose name matches the title."
    input_schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Exact note title to read."},
        },
        "required": ["title"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        title = _escape(args["title"])
        script = (
            'tell application "Notes" to get plaintext of '
            f'(first note whose name is "{title}")'
        )
        return _run_osascript(script)


class NotesSearchTool(Tool):
    name = "notes_search"
    description = "Find titles of notes whose name or body contains the query."
    input_schema = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Substring to search for."},
        },
        "required": ["query"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        query = _escape(args["query"])
        script = (
            'tell application "Notes" to get name of (notes whose '
            f'name contains "{query}" or plaintext contains "{query}")'
        )
        result = _run_osascript(script)
        if not result.ok:
            return result
        titles = _lines(result.output)
        return ToolResult(ok=True, output="\n".join(titles), meta={"titles": titles})


class NotesAppendTool(Tool):
    name = "notes_append"
    description = "Append text to the named note's body, creating the note if missing."
    input_schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Note title to append to."},
            "text": {"type": "string", "description": "Text to append to the body."},
        },
        "required": ["title", "text"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        title = _escape(args["title"])
        text = _escape(args["text"])
        script = (
            'tell application "Notes"\n'
            f'if (exists (first note whose name is "{title}")) then\n'
            f'set theNote to first note whose name is "{title}"\n'
            f'set body of theNote to (body of theNote) & "<br>{text}"\n'
            "else\n"
            f'make new note at folder "Notes" with properties '
            f'{{name:"{title}", body:"{title}<br>{text}"}}\n'
            "end if\n"
            "end tell"
        )
        result = _run_osascript(script)
        if result.ok and not result.output:
            return ToolResult(ok=True, output="Note updated")
        return result
